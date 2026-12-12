"""Règles métier du planning (spec 4.3 à 4.5, 21.5).

- Contrôles bloquants : inéligible, inapte, absent, chevauchement → refus motivé, aucune écriture.
- Contrôles non bloquants : repos, plafond, équité → justification obligatoire et journalisée.
- Génération déterministe : postes les plus contraints d'abord, score d'équité, amélioration locale
  par échanges ; aucune écriture avant validation par le chef de centre.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.competences.eligibilite import Verdict, evaluer
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.core.temps import duree_heures, fuseau, periode_creneau
from kazern.materiel.models import Engin, PosteArmement, StatutEngin
from kazern.notifications.services import notifier
from kazern.organisation.valeurs_par_defaut import defaut

from . import selectors
from .models import AffectationGarde, Creneau, ModeleCreneau, Planning
from .regles import regles as charger_regles_planning


class ErreurPlanning(Exception):
    def __init__(self, motifs):
        self.motifs = tuple(motifs) if isinstance(motifs, list | tuple) else (motifs,)
        super().__init__(" ; ".join(self.motifs))


class ErreurBloquante(ErreurPlanning):
    pass


class JustificationRequise(ErreurPlanning):
    pass


# --- Création des créneaux ---------------------------------------------------------------------


@transaction.atomic
def creer_planning(cis, mois: date) -> Planning:
    """Crée (ou complète) le planning du mois à partir des modèles de créneaux actifs."""
    mois = mois.replace(day=1)
    planning, _ = Planning.objects.get_or_create(cis=cis, mois=mois)
    engins = list(Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME))
    jour = mois
    while jour.month == mois.month:
        for modele in ModeleCreneau.objects.filter(cis=cis, actif=True):
            if modele.jours[jour.weekday()] != "1":
                continue
            debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
            creneau, cree = Creneau.objects.get_or_create(
                planning=planning, modele=modele, debut=debut, defaults={"fin": fin, "regime": modele.regime}
            )
            if cree:
                creneau.engins.set([e for e in engins if e.statut == StatutEngin.EN_SERVICE])
        jour += timedelta(days=1)
    return planning


def est_verrouille(creneau: Creneau) -> bool:
    return creneau.planning.etat == Planning.Etat.VERROUILLE or creneau.fin <= timezone.now()


# --- Situation d'un agent : occupations, charge ----------------------------------------------------


@dataclass
class Situation:
    """Occupations connues (base + proposition en cours) pour contrôler chevauchements, repos, plafond, équité."""

    occupations: dict[int, list[tuple[datetime, datetime, int | None]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    heures_mois: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    penibilite: dict[int, int] = field(default_factory=lambda: defaultdict(int))  # nuits + week-ends + fériés

    def ajouter(self, agent_id, debut, fin, creneau_id=None, penible=0, dans_le_mois=True):
        self.occupations[agent_id].append((debut, fin, creneau_id))
        if dans_le_mois:
            self.heures_mois[agent_id] += duree_heures(debut, fin)
            self.penibilite[agent_id] += penible


def situation_du_planning(planning: Planning, exclure_affectation_id=None) -> Situation:
    situation = Situation()
    debut = datetime.combine(planning.mois, datetime.min.time(), tzinfo=fuseau())
    fin = debut + relativedelta(months=1)
    feries = charger_regles_planning(planning.cis, planning.mois).feries_locaux
    qs = AffectationGarde.objects.filter(
        debut__lt=fin + timedelta(days=8), fin__gt=debut - timedelta(days=8)
    ).select_related("creneau__modele")
    if exclure_affectation_id:
        qs = qs.exclude(pk=exclure_affectation_id)
    for a in qs:
        nuit, we, ferie = selectors.caracteriser(
            a.debut, a.fin, a.creneau.modele.nuit or a.creneau.modele.duree_heures >= 24, feries
        )
        situation.ajouter(a.agent_id, a.debut, a.fin, a.creneau_id, nuit + we + ferie, debut <= a.debut < fin)
    return situation


def chevauche(debut_a, fin_a, debut_b, fin_b) -> bool:
    """Intervalles semi-ouverts [début, fin) : deux plages bout à bout (fin = début) ne se chevauchent pas."""
    return debut_a < fin_b and fin_a > debut_b


def controles(agent_id, creneau: Creneau, situation: Situation, regles, penible: int, moyenne_penibilite: float):
    """(bloquants, non bloquants) liés aux autres gardes de l'agent."""
    bloquants, alertes = [], []
    repos = timedelta(hours=regles.repos_min_heures)
    for debut, fin, creneau_id in situation.occupations.get(agent_id, []):
        if chevauche(debut, fin, creneau.debut, creneau.fin):
            bloquants.append(
                "Déjà affecté sur cette garde (autre poste)"
                if creneau_id == creneau.id
                else f"Déjà de garde du {timezone.localtime(debut):%d/%m %H:%M} au {timezone.localtime(fin):%d/%m %H:%M}"
            )
        elif creneau.debut - repos < fin <= creneau.debut or creneau.fin <= debut < creneau.fin + repos:
            ecart = min(abs((creneau.debut - fin).total_seconds()), abs((debut - creneau.fin).total_seconds())) / 3600
            alertes.append(f"Repos insuffisant ({ecart:g} h, minimum {regles.repos_min_heures:g} h)")
    fenetre = creneau.fin - timedelta(days=7)
    heures = sum(
        duree_heures(max(d, fenetre), min(f, creneau.fin))
        for d, f, _ in situation.occupations.get(agent_id, [])
        if f > fenetre and d < creneau.fin and not (d < creneau.fin and f > creneau.debut)
    ) + duree_heures(creneau.debut, creneau.fin)
    if heures > regles.plafond_heures_7j:
        alertes.append(f"Plafond dépassé ({heures:g} h sur 7 jours, maximum {regles.plafond_heures_7j:g} h)")
    if penible and situation.penibilite.get(agent_id, 0) + penible > moyenne_penibilite + regles.ecart_equite:
        alertes.append("Déséquilibre d'équité (nuits, week-ends et fériés au-dessus de la moyenne)")
    return list(dict.fromkeys(bloquants)), list(dict.fromkeys(alertes))


def _penible(creneau: Creneau, feries) -> int:
    nuit, we, ferie = selectors.caracteriser(
        creneau.debut, creneau.fin, creneau.modele.nuit or creneau.modele.duree_heures >= 24, feries
    )
    return int(nuit) + int(we) + int(ferie)


def _moyenne(situation: Situation, agent_ids) -> float:
    agent_ids = list(agent_ids)
    return sum(situation.penibilite.get(a, 0) for a in agent_ids) / len(agent_ids) if agent_ids else 0


# --- Affectation manuelle ---------------------------------------------------------------------


def verifier_lot(creneau: Creneau, poste: PosteArmement | None, agents, exclure_affectation_id=None) -> dict:
    """{agent_id: (verdict, bloquants, alertes)} pour plusieurs agents, données chargées une seule fois."""
    from kazern.competences.eligibilite import Exigence

    agents = list(agents)
    if not agents:
        return {}
    exigence = selectors.exigence_du_poste(poste) if poste else Exigence("Renfort")
    regles_comp = charger_regles(agents[0].sdis_id)
    contextes = charger_contextes([a.id for a in agents], creneau.debut, creneau.fin)
    regles = charger_regles_planning(creneau.planning.cis, creneau.debut.date())
    situation = situation_du_planning(creneau.planning, exclure_affectation_id)
    agents_cis = selectors.agents_du_cis_sur_periode(
        creneau.planning.cis_id, creneau.planning.mois, creneau.planning.mois + relativedelta(months=1)
    )
    penible = _penible(creneau, regles.feries_locaux)
    moyenne = _moyenne(situation, agents_cis.values_list("id", flat=True))
    resultat = {}
    for agent in agents:
        verdict = evaluer(contextes[agent.id], exigence, creneau.debut, creneau.fin, regles_comp)
        bloquants, alertes = controles(agent.id, creneau, situation, regles, penible, moyenne)
        # Les alertes du moteur d'éligibilité (ex. FMPA) sont informatives ; seules les règles
        # de planification (repos, plafond, équité) exigent une justification (spec 4.4).
        resultat[agent.id] = (verdict, list(verdict.motifs) + bloquants, alertes)
    return resultat


def verifier_affectation(
    creneau: Creneau, engin: Engin | None, poste: PosteArmement | None, agent, exclure_affectation_id=None
):
    """Renvoie (verdict d'éligibilité, bloquants, alertes) sans rien écrire."""
    return verifier_lot(creneau, poste, [agent], exclure_affectation_id)[agent.id]


@transaction.atomic
def affecter(
    creneau: Creneau, engin, poste, agent, acteur, justification: str = "", remplace: AffectationGarde | None = None
) -> AffectationGarde:
    if est_verrouille(creneau):
        raise ErreurBloquante("créneau verrouillé : il est terminé ou le planning est verrouillé")
    if poste and engin and poste.type_engin_id != engin.type_id:
        raise ErreurBloquante("ce poste n'existe pas sur cet engin")
    _, bloquants, alertes = verifier_affectation(creneau, engin, poste, agent, remplace.pk if remplace else None)
    if bloquants:
        raise ErreurBloquante(bloquants)
    if alertes and not justification.strip():
        raise JustificationRequise(alertes)
    occupant = (
        AffectationGarde.objects.filter(creneau=creneau, engin=engin, poste=poste)
        .exclude(pk=remplace.pk if remplace else None)
        .first()
        if poste
        else None
    )
    if occupant:
        raise ErreurBloquante(f"poste déjà tenu par {occupant.agent}")
    ancien = remplace.agent if remplace is not None else None
    try:
        with transaction.atomic():
            if remplace is not None:
                # Remplacement : la même ligne change de titulaire (les échanges et confirmations suivent).
                affectation = remplace
                affectation.agent = agent
                affectation.justification_derogation = justification.strip() if alertes else ""
                affectation.cree_par = acteur
                affectation.save(update_fields=["agent", "justification_derogation", "cree_par"])
            else:
                affectation = AffectationGarde.objects.create(
                    creneau=creneau,
                    engin=engin,
                    poste=poste,
                    agent=agent,
                    debut=creneau.debut,
                    fin=creneau.fin,
                    regime=creneau.regime,
                    justification_derogation=justification.strip() if alertes else "",
                    cree_par=acteur,
                )
    except IntegrityError as erreur:
        # Contrainte d'exclusion : écriture concurrente qui chevauche (spec 21.6).
        raise ErreurBloquante("Déjà de garde sur un créneau qui chevauche") from erreur
    from .confirmations import marquer_remplacees
    from .models import Confirmation

    if remplace is not None:
        # L'ancien titulaire n'a plus à confirmer : sa demande est close comme « remplacée ».
        Confirmation.objects.filter(affectation=affectation).exclude(agent=agent).update(
            affectation=None, etat=Confirmation.Etat.REMPLACEE
        )
    marquer_remplacees(creneau, engin, poste, agent)
    if ancien is not None and creneau.planning.etat == Planning.Etat.PUBLIE:
        _notifier_agent(ancien, "Garde retirée", f"Vous êtes remplacé : {_libelle(affectation)}.")
    journaliser(
        EvenementAudit.Action.CREATION,
        acteur=acteur,
        objet=affectation,
        apres={
            "agent": agent.pk,
            "creneau": creneau.pk,
            "poste": poste.pk if poste else None,
            "derogation": alertes if alertes else None,
        },
    )
    if creneau.planning.etat == Planning.Etat.PUBLIE:
        _notifier_modification(affectation, "Nouvelle garde", f"Vous êtes affecté : {_libelle(affectation)}.")
    return affectation


@transaction.atomic
def retirer(affectation: AffectationGarde, acteur, motif: str = "", notifier_agent: bool = True) -> None:
    if est_verrouille(affectation.creneau):
        raise ErreurBloquante("créneau verrouillé")
    planning = affectation.creneau.planning
    avant = {"agent": affectation.agent_id, "creneau": affectation.creneau_id, "poste": affectation.poste_id}
    if planning.etat == Planning.Etat.PUBLIE and notifier_agent:
        _notifier_modification(affectation, "Garde retirée", f"Vous n'êtes plus affecté : {_libelle(affectation)}.")
    journaliser(
        EvenementAudit.Action.SUPPRESSION, acteur=acteur, objet=affectation, avant=avant, apres={"motif": motif}
    )
    affectation.delete()


def _libelle(affectation: AffectationGarde) -> str:
    local = affectation.debut.astimezone(fuseau())
    poste = f"{affectation.engin} — {affectation.poste.libelle}" if affectation.poste else "renfort"
    return f"{affectation.creneau.modele.libelle} du {local:%d/%m/%Y à %H:%M}, {poste}"


def _notifier_modification(affectation, titre, message):
    _notifier_agent(affectation.agent, titre, message)


def _notifier_agent(agent, titre, message):
    if agent.utilisateur:
        notifier([agent.utilisateur], titre, message, categorie="planning", lien=reverse("planning:mes_gardes"))


# --- Génération assistée (spec 4.3, 21.5) ------------------------------------------------------


@dataclass(frozen=True)
class AffectationProposee:
    creneau_id: int
    engin_id: int
    poste_id: int
    agent_id: int


@dataclass
class Proposition:
    affectations: list[AffectationProposee] = field(default_factory=list)
    non_pourvus: list[tuple[int, int, int, str]] = field(default_factory=list)  # créneau, engin, poste, raison


def generer_proposition(planning: Planning) -> Proposition:
    """Proposition déterministe : mêmes données, même proposition. Ne fait aucune écriture."""
    creneaux = [
        c
        for c in planning.creneaux.select_related("modele", "planning").prefetch_related("engins")
        if not est_verrouille(c)
    ]
    proposition = Proposition()
    if not creneaux:
        return proposition
    regles = charger_regles_planning(planning.cis, planning.mois)
    fin_mois = planning.mois + relativedelta(months=1)
    agents = list(selectors.agents_du_cis_sur_periode(planning.cis_id, planning.mois, fin_mois).order_by("id"))
    agent_ids = [a.id for a in agents]
    regles_comp = charger_regles(planning.cis.groupement.sdis_id)
    contextes = charger_contextes(agent_ids, min(c.debut for c in creneaux), max(c.fin for c in creneaux))
    situation = situation_du_planning(planning)
    presences = selectors.presences(creneaux)
    occupes = {(a.creneau_id, a.engin_id, a.poste_id) for a in AffectationGarde.objects.filter(creneau__in=creneaux)}

    for creneau in sorted(creneaux, key=lambda c: (c.debut, c.modele.ordre, c.id)):
        postes = [
            p for p in selectors.postes_du_creneau(creneau) if (creneau.id, p.engin_id, p.poste_id) not in occupes
        ]
        if not postes:
            continue
        penible = _penible(creneau, regles.feries_locaux)
        presents = sorted(presences.par_creneau.get(creneau.id, set()) & set(agent_ids))
        moyenne = _moyenne(situation, agent_ids)

        def candidats(poste, creneau=creneau, presents=presents, penible=penible, moyenne=moyenne):
            liste = []
            for agent_id in presents:
                verdict: Verdict = evaluer(contextes[agent_id], poste.exigence, creneau.debut, creneau.fin, regles_comp)
                if not verdict.eligible:
                    continue
                bloquants, alertes = controles(agent_id, creneau, situation, regles, penible, moyenne)
                if not bloquants and not alertes:
                    liste.append(agent_id)
            return liste

        options = {p.poste_id * 100000 + p.engin_id: candidats(p) for p in postes}
        cle = lambda p: p.poste_id * 100000 + p.engin_id  # noqa: E731
        retenus: dict[int, int] = {}  # clé de poste → agent
        utilises: set[int] = set()
        # Les postes les plus contraints d'abord.
        for poste in sorted(postes, key=lambda p: (len(options[cle(p)]), p.ordre)):
            libres = [a for a in options[cle(poste)] if a not in utilises]
            if not libres:
                continue
            choisi = min(
                libres, key=lambda a: (situation.penibilite.get(a, 0) * penible, situation.heures_mois.get(a, 0), a)
            )
            retenus[cle(poste)] = choisi
            utilises.add(choisi)
        # Amélioration locale : libérer un agent placé ailleurs s'il peut être remplacé.
        for poste in sorted(postes, key=lambda p: p.ordre):
            if cle(poste) in retenus:
                continue
            for autre in sorted(postes, key=lambda p: p.ordre):
                tenant = retenus.get(cle(autre))
                if tenant is None or tenant not in options[cle(poste)]:
                    continue
                remplacants = [a for a in options[cle(autre)] if a not in utilises]
                if remplacants:
                    remplacant = min(remplacants, key=lambda a: (situation.heures_mois.get(a, 0), a))
                    retenus[cle(poste)], retenus[cle(autre)] = tenant, remplacant
                    utilises.add(remplacant)
                    break
        for poste in postes:
            agent_id = retenus.get(cle(poste))
            if agent_id is None:
                raison = (
                    "aucun agent éligible et disponible"
                    if not options[cle(poste)]
                    else "candidats déjà placés sur ce créneau"
                )
                proposition.non_pourvus.append((creneau.id, poste.engin_id, poste.poste_id, raison))
                continue
            proposition.affectations.append(AffectationProposee(creneau.id, poste.engin_id, poste.poste_id, agent_id))
            situation.ajouter(agent_id, creneau.debut, creneau.fin, creneau.id, penible)
    return proposition


@transaction.atomic
def appliquer_proposition(planning: Planning, acteur) -> Proposition:
    """Recalcule (déterministe) puis écrit la proposition validée par le chef de centre."""
    proposition = generer_proposition(planning)
    creneaux = {c.id: c for c in planning.creneaux.all()}
    for p in proposition.affectations:
        creneau = creneaux[p.creneau_id]
        AffectationGarde.objects.create(
            creneau=creneau,
            engin_id=p.engin_id,
            poste_id=p.poste_id,
            agent_id=p.agent_id,
            debut=creneau.debut,
            fin=creneau.fin,
            regime=creneau.regime,
            cree_par=acteur,
        )
    journaliser(
        EvenementAudit.Action.CREATION,
        acteur=acteur,
        objet=planning,
        apres={"generation": len(proposition.affectations), "non_pourvus": len(proposition.non_pourvus)},
    )
    return proposition


# --- Cycle de vie (spec 4.5) --------------------------------------------------------------------


@transaction.atomic
def publier(planning: Planning, acteur) -> int:
    if planning.etat != Planning.Etat.BROUILLON:
        raise ErreurBloquante("seul un brouillon peut être publié")
    planning.etat = Planning.Etat.PUBLIE
    planning.publie_le = timezone.now()
    planning.publie_par = acteur
    planning.save(update_fields=["etat", "publie_le", "publie_par"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=acteur, objet=planning, apres={"etat": "publie"})
    agents = {
        a.agent
        for a in AffectationGarde.objects.filter(creneau__planning=planning).select_related("agent__utilisateur")
    }
    utilisateurs = [a.utilisateur for a in agents if a.utilisateur]
    notifier(
        utilisateurs,
        f"Planning de {planning.mois:%m/%Y} publié",
        f"Le planning de {planning.cis.nom} est publié. Consultez vos gardes.",
        categorie="planning",
        lien=reverse("planning:mes_gardes"),
        cle_unicite=f"publication:{planning.pk}",
    )
    return len(utilisateurs)


def verrouiller_plannings_termines() -> int:
    """Tâche planifiée : un planning publié dont le mois est écoulé passe en verrouillé."""
    debut_mois = timezone.localdate().replace(day=1)
    return Planning.objects.filter(etat=Planning.Etat.PUBLIE, mois__lt=debut_mois).update(etat=Planning.Etat.VERROUILLE)


# --- Disponibilités prévisionnelles (spec 4.2) ----------------------------------------------------


def date_limite_disponibilites(cis, mois: date) -> date:
    """Dernier jour de saisie pour `mois` : le Xe jour du mois précédent (paramétrable)."""
    precedent = mois.replace(day=1) - relativedelta(months=1)
    jour = charger_regles_planning(cis, precedent).jour_limite_disponibilites
    return precedent + timedelta(days=jour - 1)


def saisie_ouverte(cis, mois: date, aujourd_hui: date | None = None) -> bool:
    aujourd_hui = aujourd_hui or timezone.localdate()
    return aujourd_hui <= date_limite_disponibilites(cis, mois)


def controler_saisie(cis, jour: date, fin: datetime, disponible: bool, aujourd_hui=None) -> None:
    """Saisie des disponibilités (demande du porteur du 12/12/2026).

    Jusqu'à la date limite, tout se déclare et se retire. Après, un agent peut encore se déclarer
    disponible, même le jour même, pour une garde ou une plage qui n'est pas terminée : le chef la voit
    aussitôt parmi les candidats. Retirer une disponibilité après la date limite reste réservé au chef.
    """
    if saisie_ouverte(cis, jour.replace(day=1), aujourd_hui):
        return
    if not disponible:
        raise ErreurBloquante(
            f"saisie close depuis le {date_limite_disponibilites(cis, jour.replace(day=1)):%d/%m/%Y} : "
            "pour retirer une disponibilité, contactez votre chef de centre"
        )
    if fin <= timezone.now():
        raise ErreurBloquante("cette garde est terminée")


def basculer_disponibilite(
    agent, cis, modele: ModeleCreneau, jour: date, disponible: bool, aujourd_hui=None, nature="garde"
) -> bool:
    from .models import Disponibilite

    if modele.cis_id != cis.pk:
        raise ErreurBloquante("ce créneau n'appartient pas au centre")
    debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
    controler_saisie(cis, jour, fin, disponible, aujourd_hui)
    if disponible:
        Disponibilite.objects.update_or_create(
            agent=agent, modele=modele, jour=jour, nature=nature, defaults={"cis": cis, "debut": debut, "fin": fin}
        )
    else:
        Disponibilite.objects.filter(agent=agent, modele=modele, jour=jour, nature=nature).delete()
    return disponible


# Plages de jour, de nuit ou libres (P3.1) : relève du centre, sinon 7 h 30.
TYPES_PLAGE = {"jour": "Jour (12 h)", "nuit": "Nuit (12 h)", "libre": "Heures choisies"}
DUREE_MAX_PLAGE = timedelta(hours=48)


def heure_releve(cis) -> time:
    modele = ModeleCreneau.objects.filter(cis=cis, actif=True).order_by("ordre", "pk").first()
    return modele.heure_debut if modele else time.fromisoformat(defaut("planning.heure_releve"))


def bornes_plage(jour: date, type_plage: str, releve: time, heure_debut=None, heure_fin=None):
    """(début, fin) en UTC. Nuit : de la relève + 12 h au lendemain ; libre : fin avant début = lendemain."""
    if type_plage == "jour":
        return periode_creneau(jour, releve, timedelta(hours=12))
    if type_plage == "nuit":
        soir = (datetime.combine(jour, releve) + timedelta(hours=12)).time()
        return periode_creneau(jour, soir, timedelta(hours=12))
    if type_plage != "libre" or heure_debut is None or heure_fin is None:
        raise ErreurBloquante("plage inconnue : choisissez jour, nuit ou des heures de début et de fin")
    duree = datetime.combine(jour, heure_fin) - datetime.combine(jour, heure_debut)
    if duree <= timedelta(0):
        duree += timedelta(days=1)
    return periode_creneau(jour, heure_debut, duree)


@transaction.atomic
def ajouter_plage(
    agent, cis, jour: date, type_plage: str, nature: str = "garde", heure_debut=None, heure_fin=None, aujourd_hui=None
):
    """Déclare une plage de disponibilité. Refus si la saisie est close ou si elle chevauche une plage déjà déclarée."""
    from .models import Disponibilite

    if nature not in Disponibilite.Nature.values:
        raise ErreurBloquante("nature inconnue : garde postée ou astreinte")
    debut, fin = bornes_plage(jour, type_plage, heure_releve(cis), heure_debut, heure_fin)
    controler_saisie(cis, jour, fin, True, aujourd_hui)
    if fin - debut > DUREE_MAX_PLAGE:
        raise ErreurBloquante("une plage dure au plus 48 heures")
    existantes = Disponibilite.objects.select_for_update().filter(
        agent=agent, nature=nature, debut__lt=fin, fin__gt=debut
    )
    if existantes.exists():
        raise ErreurBloquante("cette plage chevauche une disponibilité déjà déclarée")
    return Disponibilite.objects.create(agent=agent, cis=cis, jour=jour, nature=nature, debut=debut, fin=fin)


def supprimer_plage(agent, pk: int, aujourd_hui=None) -> None:
    from .models import Disponibilite

    plage = Disponibilite.objects.filter(agent=agent, pk=pk, modele__isnull=True).first()
    if plage is None:
        raise ErreurBloquante("plage introuvable")
    controler_saisie(plage.cis, plage.jour, plage.fin, False, aujourd_hui)
    plage.delete()


@transaction.atomic
def copier_semaine(agent, cis, lundi: date, aujourd_hui=None) -> int:
    """Recopie la semaine commençant `lundi` sur les semaines suivantes du même mois (spec 4.2)."""
    from .models import Disponibilite

    source = {
        (d.modele_id, d.jour.weekday())
        for d in Disponibilite.objects.filter(
            agent=agent,
            cis=cis,
            modele__isnull=False,
            nature="garde",
            jour__gte=lundi,
            jour__lt=lundi + timedelta(days=7),
        )
    }
    modeles = list(ModeleCreneau.objects.filter(cis=cis, actif=True))
    mois = (lundi + timedelta(days=6)).replace(day=1)
    fin = mois + relativedelta(months=1)
    copies = 0
    jour = max(lundi + timedelta(days=7), mois)
    while jour < fin:
        for modele in modeles:
            if modele.jours[jour.weekday()] != "1":
                continue
            voulu = (modele.pk, jour.weekday()) in source
            basculer_disponibilite(agent, cis, modele, jour, voulu, aujourd_hui)
            copies += voulu
        jour += timedelta(days=1)
    return copies


def relancer_disponibilites(aujourd_hui: date | None = None) -> int:
    """Tâche planifiée : relance les SPV sans disponibilité pour le mois suivant, 5 et 2 jours avant la limite."""
    from kazern.organisation.models import CIS

    from .models import Disponibilite

    aujourd_hui = aujourd_hui or timezone.localdate()
    mois = aujourd_hui.replace(day=1) + relativedelta(months=1)
    relances = 0
    for cis in CIS.objects.filter(actif=True):
        limite = date_limite_disponibilites(cis, mois)
        if (limite - aujourd_hui).days not in (5, 2):
            continue
        agents = selectors.agents_du_cis_sur_periode(cis.pk, mois, mois + relativedelta(months=1)).filter(
            statut="spv", utilisateur__isnull=False
        )
        ont_saisi = set(
            Disponibilite.objects.filter(cis=cis, jour__gte=mois, jour__lt=mois + relativedelta(months=1)).values_list(
                "agent_id", flat=True
            )
        )
        destinataires = [a.utilisateur for a in agents if a.pk not in ont_saisi]
        relances += (
            notifier(
                destinataires,
                "Disponibilités à saisir",
                f"Saisissez vos disponibilités de {mois:%m/%Y} pour {cis.nom} avant le {limite:%d/%m}.",
                categorie="planning",
                lien=reverse("planning:disponibilites") + f"?mois={mois:%Y-%m}",
                cle_unicite=f"relance-dispo:{cis.pk}:{mois:%Y-%m}:{(limite - aujourd_hui).days}",
            )
            or 0
        )
    return relances


# --- Échanges et remplacements (spec 4.5) ---------------------------------------------------------


@transaction.atomic
def demander_echange(affectation: AffectationGarde, demandeur, remplacant, motif: str = ""):
    from .models import Echange

    if est_verrouille(affectation.creneau):
        raise ErreurBloquante("créneau verrouillé")
    if affectation.agent_id != demandeur.pk:
        raise ErreurBloquante("seul l'agent affecté peut demander un échange")
    if remplacant.pk == demandeur.pk:
        raise ErreurBloquante("choisissez un autre agent")
    if Echange.objects.filter(affectation=affectation, etat__in=[Echange.Etat.DEMANDE, Echange.Etat.ACCEPTE]).exists():
        raise ErreurBloquante("un échange est déjà en cours pour cette garde")
    _, bloquants, _ = verifier_affectation(
        affectation.creneau, affectation.engin, affectation.poste, remplacant, affectation.pk
    )
    if bloquants:
        raise ErreurBloquante([f"{remplacant} ne peut pas tenir ce poste : {m}" for m in bloquants])
    echange = Echange.objects.create(affectation=affectation, demandeur=demandeur, remplacant=remplacant, motif=motif)
    journaliser(EvenementAudit.Action.CREATION, acteur=demandeur.utilisateur, objet=echange)
    if remplacant.utilisateur:
        notifier(
            [remplacant.utilisateur],
            "Demande de remplacement",
            f"{demandeur} vous propose de le remplacer : {_libelle(affectation)}.",
            categorie="planning",
            lien=reverse("planning:echanges"),
        )
    return echange


@transaction.atomic
def repondre_echange(echange, remplacant, accepte: bool):
    from .models import Echange

    if echange.remplacant_id != remplacant.pk or echange.etat != Echange.Etat.DEMANDE:
        raise ErreurBloquante("cette demande ne vous attend pas")
    echange.etat = Echange.Etat.ACCEPTE if accepte else Echange.Etat.REFUSE
    echange.traite_le = timezone.now()
    echange.save(update_fields=["etat", "traite_le"])
    journaliser(
        EvenementAudit.Action.MODIFICATION, acteur=remplacant.utilisateur, objet=echange, apres={"etat": echange.etat}
    )
    if echange.demandeur.utilisateur:
        notifier(
            [echange.demandeur.utilisateur],
            "Remplacement accepté" if accepte else "Remplacement refusé",
            f"{remplacant} a {'accepté' if accepte else 'refusé'} votre demande.",
            categorie="planning",
            lien=reverse("planning:echanges"),
        )
    return echange


@transaction.atomic
def valider_echange(echange, acteur, valide: bool, commentaire: str = "", justification: str = ""):
    """Validation par le chef : contrôle d'éligibilité, puis remplacement de l'affectation."""
    from .models import Echange

    if echange.etat != Echange.Etat.ACCEPTE:
        raise ErreurBloquante("l'échange n'attend pas de validation")
    affectation = echange.affectation
    if valide:
        affecter(
            affectation.creneau,
            affectation.engin,
            affectation.poste,
            echange.remplacant,
            acteur,
            justification=justification,
            remplace=affectation,
        )
    echange.etat = Echange.Etat.VALIDE if valide else Echange.Etat.REFUSE
    echange.commentaire = commentaire
    echange.valide_par = acteur
    echange.traite_le = timezone.now()
    echange.save(update_fields=["etat", "commentaire", "valide_par", "traite_le"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=acteur, objet=echange, apres={"etat": echange.etat})
    destinataires = [a.utilisateur for a in (echange.demandeur, echange.remplacant) if a.utilisateur]
    notifier(
        destinataires,
        "Échange validé" if valide else "Échange refusé",
        f"Échange {echange.demandeur} → {echange.remplacant} {'validé' if valide else 'refusé'} par le chef.",
        categorie="planning",
        lien=reverse("planning:mes_gardes"),
    )
    return echange
