"""Formations : sessions et inscriptions, sapeurs en retard de compétences et postes perdus.

S'appuie sur kazern.competences (règles, moteur d'éligibilité) et sur les obligations calculées
pour l'espace du sapeur (kazern.personnel.espace) : rien n'est recalculé à part.
"""

from dataclasses import dataclass, field, replace
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.competences.models import CompetenceAgent, Mode, SeanceMaintien
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.personnel import espace

from .models import Inscription, SessionFormation

Action = EvenementAudit.Action
EN_RETARD = (espace.A_REFAIRE, espace.INVALIDE)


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


def enregistrer_session(session: SessionFormation, par) -> SessionFormation:
    if session.fin <= session.debut:
        raise ValidationError("La fin doit suivre le début.")
    if session.nature != SessionFormation.Nature.AUTRE and session.competence_id is None:
        raise ValidationError("Choisissez la compétence visée par la session.")
    if session.pk and session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Une session close ne se modifie plus.")
    creation = session.pk is None
    if creation:
        session.cree_par = par
    session.full_clean()
    with transaction.atomic():
        session.save()
        journaliser(
            Action.CREATION if creation else Action.MODIFICATION,
            acteur=par,
            objet=session,
            apres={"intitule": session.intitule, "debut": session.debut.isoformat(), "nature": session.nature},
        )
    return session


def inscrire(session: SessionFormation, agents, par) -> int:
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Les inscriptions sont closes.")
    deja = set(session.inscriptions.values_list("agent_id", flat=True))
    nouveaux = [a for a in agents if a.id not in deja]
    if session.places is not None and len(deja) + len(nouveaux) > session.places:
        raise ValidationError(f"Plus que {max(0, session.places - len(deja))} place(s) libre(s).")
    with transaction.atomic():
        Inscription.objects.bulk_create([Inscription(session=session, agent=a) for a in nouveaux])
        journaliser(Action.MODIFICATION, acteur=par, objet=session, apres={"inscrits": [a.id for a in nouveaux]})
    return len(nouveaux)


def desinscrire(session: SessionFormation, agent, par) -> None:
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Les inscriptions sont closes.")
    session.inscriptions.filter(agent=agent).delete()
    journaliser(Action.MODIFICATION, acteur=par, objet=session, apres={"desinscrit": agent.id})


@transaction.atomic
def cloturer(session: SessionFormation, presents: set[int], par) -> dict:
    """Pointe les présences et reporte la formation sur les compétences des présents."""
    session = SessionFormation.objects.select_for_update().get(pk=session.pk)
    if session.etat != SessionFormation.Etat.PREVUE:
        raise ValidationError("Cette session est déjà close.")
    jour = timezone.localtime(session.fin).date()
    bilan = {"presents": 0, "absents": 0, "reportes": 0}
    for inscription in session.inscriptions.select_related("agent"):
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
