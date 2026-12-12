"""Prévisions d'effectifs (spec 6) : potentiel prévisionnel sur l'horizon, postes critiques, carte de chaleur, alertes.

Le calcul part du planning (gardes affectées, brouillon compris : c'est le planning voulu) et retire les
affectations qui ne tiendront pas à la date du créneau : absence posée depuis, aptitude ou compétence qui
expire avant la fin de la garde, titre périmé. Une affectation faite par dérogation justifiée reste comptée.
Les agents disponibles non affectés sont signalés comme renforts possibles. Aucun planning n'est modifié.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.utils import timezone

from kazern.competences.eligibilite import Exigence, evaluer
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.core.temps import fuseau

from .models import AffectationGarde, Creneau, ObjectifPOJ
from .regles import regles
from .selectors import LignePOJ, couverture_poj, exigence_du_poste, presences

TRANCHE_HEURES = 2  # carte de chaleur : 12 tranches de 2 heures
JOURS_SEMAINE = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
GARDE_SANS_POSTE = Exigence(libelle="garde")


@dataclass
class AgentPerdu:
    agent: str
    engin: str
    poste: str
    motif: str


@dataclass
class PosteVacant:
    engin: str
    poste: str
    fonction: str


@dataclass
class CreneauPrevu:
    creneau: Creneau
    jour: date
    lignes: list[LignePOJ] = field(default_factory=list)
    perdus: list[AgentPerdu] = field(default_factory=list)
    postes_vacants: list[PosteVacant] = field(default_factory=list)
    renforts: list[str] = field(default_factory=list)  # disponibles non affectés

    @property
    def attendu(self) -> int:
        return sum(ligne.attendu for ligne in self.lignes)

    @property
    def affectes(self) -> int:
        return sum(ligne.affectes for ligne in self.lignes)

    @property
    def manque(self) -> int:
        return sum(ligne.manque for ligne in self.lignes)

    @property
    def sous_poj(self) -> bool:
        return self.manque > 0 or bool(self.postes_vacants)

    @property
    def etat(self) -> tuple[str, str]:
        if not self.lignes:
            return "inactif", "Sans objectif"
        if self.manque >= 3:
            return "alerte", f"{self.manque} manquants"
        if self.sous_poj:
            return (
                "attente",
                f"{self.manque} manquant{'s' if self.manque > 1 else ''}" if self.manque else "Poste vacant",
            )
        return "ok", "POJ tenu"


@dataclass
class Case:
    valeur: int | None  # manque maximal ; None : aucun créneau sur cette tranche
    occurrences: int = 0

    @property
    def niveau(self) -> str:
        if self.valeur is None:
            return "vide"
        if self.valeur == 0:
            return "ok"
        return "alerte" if self.valeur >= 3 else "attente"

    @property
    def libelle(self) -> str:
        if self.valeur is None:
            return "Aucune garde"
        if self.valeur == 0:
            return "POJ tenu"
        return f"Jusqu'à {self.valeur} manquant{'s' if self.valeur > 1 else ''}"


@dataclass
class CarteChaleur:
    tranches: list[str]
    lignes: list[tuple[str, list[Case]]]


@dataclass
class Prevision:
    debut: date
    jours: int
    creneaux: list[CreneauPrevu]
    jours_non_planifies: list[date]
    a_des_objectifs: bool

    @property
    def sous_poj(self) -> list[CreneauPrevu]:
        return [c for c in self.creneaux if c.sous_poj]

    @property
    def nb_postes_vacants(self) -> int:
        return sum(len(c.postes_vacants) for c in self.creneaux)

    @property
    def nb_perdus(self) -> int:
        return sum(len(c.perdus) for c in self.creneaux)

    def carte(self) -> CarteChaleur:
        return carte_chaleur(self.creneaux)


def horizon(cis, jour: date | None = None) -> tuple[int, int]:
    """(horizon de prévision, délai d'anticipation des alertes) en jours, paramètres datés du centre."""
    r = regles(cis, jour or timezone.localdate())
    return r.horizon_poj_jours, r.anticipation_poj_jours


def prevoir(cis, debut: date, jours: int) -> Prevision:
    """Potentiel prévisionnel de `debut` sur `jours` jours (requêtes en nombre fixe, quel que soit l'horizon)."""
    tz = fuseau()
    t0 = datetime.combine(debut, datetime.min.time(), tzinfo=tz)
    t1 = t0 + timedelta(days=jours)
    creneaux = list(
        Creneau.objects.filter(planning__cis=cis, debut__gte=t0, debut__lt=t1)
        .select_related("modele", "planning")
        .order_by("debut", "modele__ordre")
    )
    objectifs = list(ObjectifPOJ.objects.filter(cis=cis, actif=True).select_related("type_engin"))
    planifies = {c.debut.astimezone(tz).date() for c in creneaux}
    non_planifies = [d for i in range(jours) if (d := debut + timedelta(days=i)) not in planifies]
    if not creneaux:
        return Prevision(debut, jours, [], non_planifies, bool(objectifs))

    affectations = list(
        AffectationGarde.objects.filter(creneau__in=creneaux)
        .select_related("agent", "engin", "poste__type_engin")
        .prefetch_related("poste__competences", "poste__titres")
    )
    contextes = charger_contextes({a.agent_id for a in affectations}, t0, t1)
    regles_competences = charger_regles(cis.sdis.pk)
    perdus_par_creneau = defaultdict(list)
    exclues = set()
    occupes = set()  # (créneau, engin, poste) tenus par une affectation qui tiendra
    affectes = defaultdict(set)
    for a in affectations:
        affectes[a.creneau_id].add(a.agent_id)
        # T31 (A07) : l'éligibilité (aptitude, absence, compétence, titre) est toujours recalculée. Une
        # justification ne déroge qu'aux règles de planification (repos, plafond, équité), que `evaluer`
        # ne contrôle pas : elle ne doit pas masquer une inaptitude ou une absence survenue depuis.
        exigence = exigence_du_poste(a.poste) if a.poste_id else GARDE_SANS_POSTE
        verdict = evaluer(contextes[a.agent_id], exigence, a.debut, a.fin, regles_competences)
        if not verdict.eligible:
            exclues.add(a.pk)
            perdus_par_creneau[a.creneau_id].append(
                AgentPerdu(
                    agent=a.agent.nom_complet,
                    engin=a.engin.indicatif if a.engin_id else "Renfort",
                    poste=a.poste.libelle if a.poste_id else "—",
                    motif=verdict.motifs[0],
                )
            )
        elif a.poste_id:
            occupes.add((a.creneau_id, a.engin_id, a.poste_id))

    lignes = couverture_poj(cis.pk, creneaux, objectifs, exclure_affectations=exclues) if objectifs else []
    lignes_par_creneau = defaultdict(list)
    for ligne in lignes:
        lignes_par_creneau[ligne.creneau.pk].append(ligne)
    postes_par_type = _postes_obligatoires({ligne.type_engin.pk for ligne in lignes})
    dispo = presences(creneaux)
    noms = dict(_agents_noms({agent for ids in dispo.par_creneau.values() for agent in ids}))

    resultat = []
    for creneau in creneaux:
        prevu = CreneauPrevu(
            creneau=creneau,
            jour=creneau.debut.astimezone(tz).date(),
            lignes=lignes_par_creneau.get(creneau.pk, []),
            perdus=perdus_par_creneau.get(creneau.pk, []),
        )
        for ligne in prevu.lignes:
            for engin, _ in ligne.engins:
                for poste in postes_par_type.get(engin.type_id, ()):
                    if (creneau.pk, engin.pk, poste.pk) not in occupes:
                        prevu.postes_vacants.append(
                            PosteVacant(engin.indicatif, poste.libelle, poste.get_fonction_display().lower())
                        )
        if prevu.sous_poj:
            prevu.renforts = sorted(noms[i] for i in dispo.par_creneau.get(creneau.pk, set()) - affectes[creneau.pk])
        resultat.append(prevu)
    return Prevision(debut, jours, resultat, non_planifies, bool(objectifs))


def _postes_obligatoires(type_ids) -> dict[int, list]:
    from kazern.materiel.models import PosteArmement

    postes = defaultdict(list)
    for poste in PosteArmement.objects.filter(type_engin_id__in=type_ids, obligatoire=True).order_by("ordre", "pk"):
        postes[poste.type_engin_id].append(poste)
    return postes


def _agents_noms(ids):
    from kazern.personnel.models import Agent

    if not ids:
        return []
    return [(a.pk, a.nom_complet) for a in Agent.objects.filter(pk__in=ids, actif=True)]


def carte_chaleur(creneaux: list[CreneauPrevu]) -> CarteChaleur:
    """Jour de la semaine × tranche horaire : le plus fort manque prévu sur l'horizon (heure locale)."""
    tz = fuseau()
    nb = 24 // TRANCHE_HEURES
    cases = [[Case(None) for _ in range(nb)] for _ in range(7)]
    for prevu in creneaux:
        if not prevu.lignes:
            continue
        manque = prevu.manque + (1 if prevu.postes_vacants and not prevu.manque else 0)
        instant = prevu.creneau.debut.astimezone(tz).replace(minute=0, second=0, microsecond=0)
        fin = prevu.creneau.fin.astimezone(tz)
        vues = set()
        while instant < fin:
            cle = (instant.weekday(), instant.hour // TRANCHE_HEURES)
            if cle not in vues:
                vues.add(cle)
                case = cases[cle[0]][cle[1]]
                case.valeur = max(case.valeur or 0, manque)
                case.occurrences += 1
            instant += timedelta(hours=1)
    tranches = [f"{h:02d} h" for h in range(0, 24, TRANCHE_HEURES)]
    return CarteChaleur(tranches, list(zip(JOURS_SEMAINE, cases, strict=True)))


def alerter(cis, jour: date | None = None) -> int:
    """Prévient les chefs de centre des créneaux sous le POJ dans le délai d'anticipation (une fois par manque)."""
    from kazern.comptes.models import Habilitation, Role
    from kazern.notifications.services import notifier

    jour = jour or timezone.localdate()
    _, anticipation = horizon(cis, jour)
    prevision = prevoir(cis, jour, anticipation)
    if not prevision.sous_poj:
        return 0
    chefs = [
        h.utilisateur
        for h in Habilitation.objects.filter(role=Role.CHEF_CENTRE, cis=cis)
        .filter(debut__lte=jour)
        .exclude(fin__lt=jour)
        .select_related("utilisateur")
    ]
    from django.urls import reverse

    envoyees = 0
    for prevu in prevision.sous_poj:
        creneau = prevu.creneau
        debut = creneau.debut.astimezone(fuseau())
        details = ", ".join(
            f"{ligne.type_engin.code} : {ligne.libelle_manque}" for ligne in prevu.lignes if ligne.manque
        )
        vacants = ", ".join(f"{p.poste} {p.engin}" for p in prevu.postes_vacants[:3])
        message = f"{creneau.modele.libelle} du {debut:%d/%m à %H:%M} : " + " ; ".join(
            x for x in (details, f"postes vacants : {vacants}" if vacants else "") if x
        )
        envoyees += len(
            notifier(
                chefs,
                f"POJ non tenu le {debut:%d/%m}",
                message + ".",
                categorie="poj",
                lien=reverse("planning:previsions"),
                cle_unicite=f"poj:{creneau.pk}:{prevu.manque}:{len(prevu.postes_vacants)}",
                sms=f"Kazern : POJ non tenu {debut:%d/%m %H:%M} ({prevu.manque} manquant(s)).",
                cis=cis,
            )
        )
    return envoyees
