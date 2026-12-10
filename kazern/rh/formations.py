"""Formations : sessions et inscriptions, sapeurs en retard de compétences et postes perdus.

S'appuie sur kazern.competences (règles, moteur d'éligibilité) et sur les obligations calculées
pour l'espace du sapeur (kazern.personnel.espace) : rien n'est recalculé à part.
"""

import calendar
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.competences.models import CompetenceAgent, Mode, SeanceMaintien
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.personnel import espace

from .models import Emargement, Inscription, SeanceFormation, SessionFormation

Action = EvenementAudit.Action
EN_RETARD = (espace.A_REFAIRE, espace.INVALIDE)
SEANCES_MAX = 120  # garde-fou : une session ne couvre pas plus de 120 séances
Modalite = SessionFormation.Modalite
Presence = Inscription.Presence


@dataclass
class Incomplet:
    agent: object
    manques: list = field(default_factory=list)  # obligations recyclage / FMPA en retard
    absences: list = field(default_factory=list)  # sessions manquées dans l'année
    postes_perdus: list = field(default_factory=list)  # (poste, motif)


def incomplets(agents, cis, jour=None, *, contextes=None, regles=None) -> list[Incomplet]:
    """Sapeurs dont un recyclage ou une FMPA est en retard, ou qui ont manqué une session dans l'année.

    `contextes` et `regles` peuvent être fournis par l'appelant qui les a déjà chargés (accueil du chef
    de centre) : ils ne sont alors pas relus.
    """
    jour = jour or timezone.localdate()
    agents = [a for a in agents if a.actif]
    if not agents:
        return []
    if contextes is None:
        contextes = charger_contextes([a.id for a in agents])
    if regles is None:
        regles = charger_regles(agents[0].sdis_id)
    absences = {}
    for inscription in Inscription.objects.filter(
        agent__in=agents,
        presence=Inscription.Presence.ABSENT,
        session__debut__date__gte=jour - timedelta(days=365),
    ).select_related("session"):
        absences.setdefault(inscription.agent_id, []).append(inscription.session)
    resultat = []
    for agent in agents:
        manques = [o for o in espace.obligations_competences(contextes[agent.id], regles, jour) if o.etat in EN_RETARD]
        if manques or agent.id in absences:
            resultat.append(Incomplet(agent=agent, manques=manques, absences=absences.get(agent.id, [])))
    _postes_perdus(resultat, cis, contextes, regles)
    return sorted(resultat, key=lambda i: (-len(i.postes_perdus), -len(i.manques), i.agent.nom))


def _postes_perdus(lignes: list[Incomplet], cis, contextes, regles) -> None:
    """Postes d'armement du centre que l'agent ne peut plus tenir alors qu'il en détient les compétences."""
    if not lignes:
        return
    from kazern.competences.eligibilite import evaluer
    from kazern.materiel.models import Engin, PosteArmement
    from kazern.planning.selectors import exigence_du_poste

    maintenant = timezone.now()
    types = Engin.objects.filter(cis=cis).exclude(statut="reforme").values("type_id")
    postes = (
        PosteArmement.objects.filter(type_engin_id__in=types)
        .select_related("type_engin")
        .prefetch_related("competences", "titres")
        .order_by("type_engin__code", "ordre")
    )
    agents = [ligne.agent for ligne in lignes]
    par_agent = {ligne.agent.id: ligne for ligne in lignes}
    # Contextes réduits à l'instant présent (absences en cours), sans relecture : même filtre que
    # `charger_contextes(ids, maintenant, maintenant)`. Règles reçues de l'appelant.
    instantanes = {
        a.id: replace(
            contextes[a.id],
            indisponibilites=[i for i in contextes[a.id].indisponibilites if i.debut < maintenant < i.fin],
        )
        for a in agents
    }
    for poste in postes:
        exigence = exigence_du_poste(poste)
        if not exigence.competences:
            continue
        for agent in agents:
            detenues = contextes[agent.id].competences
            verdict = evaluer(instantanes[agent.id], exigence, maintenant, maintenant, regles)
            if not verdict.eligible and set(exigence.competences) <= set(detenues):
                par_agent[agent.id].postes_perdus.append(
                    (exigence.libelle, verdict.motifs[0] if verdict.motifs else "")
                )


def concernes(session: SessionFormation, agents) -> list:
    """Agents à qui la session servirait, avec la raison (état de la compétence visée)."""
    from kazern.competences import eligibilite as elig

    if session.competence_id is None:
        return []
    jour = timezone.localdate()
    contextes = charger_contextes([a.id for a in agents])
    regles = charger_regles(session.competence.sdis_id)
    regle = regles.get(session.competence_id)
    deja = set(session.inscriptions.values_list("agent_id", flat=True))
    resultat = []
    for agent in agents:
        if agent.id in deja or not agent.actif or regle is None:
            continue
        detient = session.competence_id in contextes[agent.id].competences
        if session.nature == SessionFormation.Nature.INITIALE:
            if not detient:
                resultat.append((agent, "Ne détient pas la compétence"))
        elif detient:
            etat, precision = elig.etat_competence(contextes[agent.id], regle, regles, jour)
            if etat != elig.VALIDE:
                resultat.append((agent, precision.capitalize() if precision else elig.LIBELLES_ETATS[etat]))
    return resultat


def calculer_seances(session: SessionFormation) -> list[tuple[datetime, datetime]]:
    """Séances déduites de la modalité : séance unique, ou une séance par jour retenu entre les deux dates."""
    if session.fin <= session.debut:
        raise ValidationError("La fin doit suivre le début.")
    if session.modalite == Modalite.UNIQUE:
        return [(session.debut, session.fin)]
    debut, fin = timezone.localtime(session.debut), timezone.localtime(session.fin)
    if fin.time() <= debut.time():
        raise ValidationError(
            "Chaque jour de séance, l'heure de fin doit suivre l'heure de début (ex. du 05/01 18:30 au 26/01 21:30)."
        )
    jours = session.jours or ""
    if session.modalite == Modalite.SOIREES and not (len(jours) == 7 and set(jours) <= {"0", "1"} and "1" in jours):
        raise ValidationError({"jours": "7 chiffres 0 ou 1, au moins un soir de séance."})
    seances = []
    jour = debut.date()
    while jour <= fin.date():
        retenu = (
            session.modalite == Modalite.BLOC
            or (session.modalite == Modalite.WEEK_ENDS and jour.weekday() >= 5)
            or (session.modalite == Modalite.SOIREES and jours[jour.weekday()] == "1")
        )
        if retenu:
            seances.append(
                (
                    datetime.combine(jour, debut.timetz()).replace(tzinfo=debut.tzinfo),
                    datetime.combine(jour, fin.timetz()).replace(tzinfo=debut.tzinfo),
                )
            )
        jour += timedelta(days=1)
    if not seances:
        raise ValidationError("Aucune séance entre ces dates pour cette modalité.")
    if len(seances) > SEANCES_MAX:
        raise ValidationError(f"Plus de {SEANCES_MAX} séances : découpez la formation en plusieurs sessions.")
    return seances


def enregistrer_session(session: SessionFormation, par) -> SessionFormation:
    if session.nature != SessionFormation.Nature.AUTRE and session.competence_id is None:
        raise ValidationError("Choisissez la compétence visée par la session.")
    if session.pk and session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Une session close ne se modifie plus.")
    seances = calculer_seances(session)
    creation = session.pk is None
    if creation:
        session.cree_par = par
    session.full_clean()
    with transaction.atomic():
        session.save()
        existantes = list(session.seances.values_list("debut", "fin"))
        if existantes != seances:
            if Emargement.objects.filter(seance__session=session).exists():
                raise ValidationError("Des présences sont déjà pointées : les séances ne peuvent plus changer.")
            session.seances.all().delete()
            SeanceFormation.objects.bulk_create([SeanceFormation(session=session, debut=d, fin=f) for d, f in seances])
        journaliser(
            Action.CREATION if creation else Action.MODIFICATION,
            acteur=par,
            objet=session,
            apres={
                "intitule": session.intitule,
                "debut": session.debut.isoformat(),
                "nature": session.nature,
                "modalite": session.modalite,
                "seances": len(seances),
            },
        )
    return session


def _prevenir(session: SessionFormation, agents, titre: str, message: str) -> None:
    from django.urls import reverse

    from kazern.notifications.services import notifier

    notifier(
        [a.utilisateur for a in agents if a.utilisateur_id],
        titre,
        message,
        categorie="formation",
        lien=reverse("rh:calendrier_formations") + f"?annee={timezone.localtime(session.debut).year}",
        cis=session.cis,
    )


def _resume(session: SessionFormation) -> str:
    debut = timezone.localtime(session.debut)
    nombre = session.seances.count()
    seances = f", {nombre} séances ({session.get_modalite_display().lower()})" if nombre > 1 else ""
    lieu = f", {session.lieu}" if session.lieu else ""
    return f"« {session.intitule} » à partir du {debut:%d/%m/%Y à %H:%M}{seances}{lieu}"


def inscrire(session: SessionFormation, agents, par) -> dict:
    """Inscrit dans la limite des places ; au-delà, en liste d'attente. Chacun reçoit sa convocation."""
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Les inscriptions sont closes.")
    deja = set(session.inscriptions.values_list("agent_id", flat=True))
    nouveaux = [a for a in agents if a.id not in deja]
    occupees = session.inscriptions.filter(presence=Presence.INSCRIT).count()
    libres = None if session.places is None else max(0, session.places - occupees)
    retenus = nouveaux if libres is None else nouveaux[:libres]
    attente = [] if libres is None else nouveaux[libres:]
    with transaction.atomic():
        Inscription.objects.bulk_create(
            [Inscription(session=session, agent=a) for a in retenus]
            + [Inscription(session=session, agent=a, presence=Presence.ATTENTE) for a in attente]
        )
        journaliser(
            Action.MODIFICATION,
            acteur=par,
            objet=session,
            apres={"inscrits": [a.id for a in retenus], "attente": [a.id for a in attente]},
        )
    if retenus:
        _prevenir(session, retenus, "Convocation en formation", f"Vous êtes inscrit à {_resume(session)}.")
    if attente:
        _prevenir(
            session,
            attente,
            "Formation : liste d'attente",
            f"La session {_resume(session)} est complète : vous êtes en liste d'attente.",
        )
    return {"inscrits": len(retenus), "attente": len(attente)}


def desinscrire(session: SessionFormation, agent, par) -> None:
    """Désinscrit ; une place libérée revient au premier de la liste d'attente, qui est convoqué."""
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Les inscriptions sont closes.")
    with transaction.atomic():
        inscription = session.inscriptions.filter(agent=agent).first()
        if inscription is None:
            return
        liberait = inscription.presence == Presence.INSCRIT
        inscription.delete()
        promu = None
        if liberait:
            promu = (
                session.inscriptions.select_for_update()
                .filter(presence=Presence.ATTENTE)
                .select_related("agent")
                .order_by("inscrit_le", "pk")
                .first()
            )
            if promu is not None:
                promu.presence = Presence.INSCRIT
                promu.save(update_fields=["presence"])
        journaliser(
            Action.MODIFICATION,
            acteur=par,
            objet=session,
            apres={"desinscrit": agent.id, "promu": promu.agent_id if promu else None},
        )
    if promu is not None:
        _prevenir(session, [promu.agent], "Convocation en formation", f"Une place s'est libérée : {_resume(session)}.")


def emarger(seance: SeanceFormation, presents: set[int], par) -> int:
    """Pointe la présence de chaque inscrit à la séance (présent ou absent), corrigeable jusqu'à la clôture."""
    session = SessionFormation.objects.get(pk=seance.session_id)  # état relu : la session a pu être close
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("La session est close : l'émargement est figé.")
    if seance.debut > timezone.now():
        raise ValidationError("Cette séance n'a pas encore commencé.")
    inscriptions = list(session.inscriptions.filter(presence=Presence.INSCRIT))
    with transaction.atomic():
        for inscription in inscriptions:
            Emargement.objects.update_or_create(
                seance=seance,
                inscription=inscription,
                defaults={"present": inscription.agent_id in presents, "pointe_par": par},
            )
        journaliser(
            Action.MODIFICATION,
            acteur=par,
            objet=session,
            apres={"emargement": seance.debut.isoformat(), "presents": sorted(presents)},
        )
    return len(inscriptions)


def presents_proposes(session: SessionFormation) -> set[int]:
    """Présents à toutes les séances déjà pointées (tous les inscrits si rien n'est pointé)."""
    inscrits = dict(session.inscriptions.filter(presence=Presence.INSCRIT).values_list("pk", "agent_id"))
    absents = set(
        Emargement.objects.filter(inscription_id__in=inscrits, present=False).values_list("inscription_id", flat=True)
    )
    return {agent for pk, agent in inscrits.items() if pk not in absents}


# --- Calendrier annuel ------------------------------------------------------------------------------


@dataclass
class JourCalendrier:
    jour: date | None
    seances: list = field(default_factory=list)


@dataclass
class MoisCalendrier:
    mois: date
    semaines: list[list[JourCalendrier]]
    sessions: list


def calendrier_annuel(cis, annee: int) -> list[MoisCalendrier]:
    """Douze mois : chaque jour porte ses séances ; chaque mois liste les sessions qui y ont une séance."""
    tz = timezone.get_current_timezone()
    debut = datetime(annee, 1, 1, tzinfo=tz)
    seances = list(
        SeanceFormation.objects.filter(
            session__cis=cis, debut__gte=debut, debut__lt=datetime(annee + 1, 1, 1, tzinfo=tz)
        )
        .exclude(session__etat=SessionFormation.Etat.ANNULEE)
        .select_related("session__competence")
        .order_by("debut")
    )
    par_jour: dict[date, list] = {}
    for seance in seances:
        par_jour.setdefault(timezone.localtime(seance.debut).date(), []).append(seance)
    resultat = []
    for mois in range(1, 13):
        semaines = [
            [JourCalendrier(j if j.month == mois else None, par_jour.get(j, []) if j.month == mois else []) for j in s]
            for s in calendar.Calendar().monthdatescalendar(annee, mois)
        ]
        sessions = list(dict.fromkeys(se.session for j, liste in par_jour.items() if j.month == mois for se in liste))
        resultat.append(MoisCalendrier(date(annee, mois, 1), semaines, sessions))
    return resultat


@transaction.atomic
def cloturer(session: SessionFormation, presents: set[int], par) -> dict:
    """Pointe les présences et reporte la formation sur les compétences des présents."""
    session = SessionFormation.objects.select_for_update().get(pk=session.pk)
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Cette session est déjà close.")
    jour = timezone.localtime(session.fin).date()
    bilan = {"presents": 0, "absents": 0, "reportes": 0}
    for inscription in session.inscriptions.filter(presence=Presence.INSCRIT).select_related("agent"):
        present = inscription.agent_id in presents
        inscription.presence = Inscription.Presence.PRESENT if present else Inscription.Presence.ABSENT
        inscription.save(update_fields=["presence"])
        bilan["presents" if present else "absents"] += 1
        if present and session.competence_id and _reporter(session, inscription.agent, jour, par):
            bilan["reportes"] += 1
    session.etat = SessionFormation.Etat.CLOTUREE
    session.cloturee_le = timezone.now()
    session.save(update_fields=["etat", "cloturee_le"])
    journaliser(Action.MODIFICATION, acteur=par, objet=session, apres={"etat": session.etat} | bilan)
    return bilan


def _reporter(session, agent, jour, par) -> bool:
    Nature = SessionFormation.Nature
    if session.nature == Nature.INITIALE:
        detenue, creee = CompetenceAgent.objects.get_or_create(
            agent=agent,
            competence=session.competence,
            defaults={"obtenue_le": jour, "derniere_validation": jour, "mode": Mode.FORMATION_INITIALE},
        )
        if not creee and detenue.derniere_validation < jour:
            detenue.derniere_validation = jour
            detenue.save(update_fields=["derniere_validation"])
        return True
    if session.nature == Nature.RECYCLAGE:
        return bool(
            CompetenceAgent.objects.filter(
                agent=agent, competence=session.competence, derniere_validation__lt=jour
            ).update(derniere_validation=jour)
        )
    if session.nature == Nature.FMPA and session.heures:
        seance = SeanceMaintien.objects.create(
            agent=agent,
            date=jour,
            heures=session.heures,
            nature=SeanceMaintien.Nature.FMPA,
            libelle=session.intitule[:150],
            saisie_par=par,
        )
        seance.competences.set([session.competence])
        return True
    return False


def annuler(session: SessionFormation, par) -> None:
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Cette session est déjà close.")
    session.etat = SessionFormation.Etat.ANNULEE
    session.save(update_fields=["etat"])
    journaliser(Action.MODIFICATION, acteur=par, objet=session, apres={"etat": session.etat})
