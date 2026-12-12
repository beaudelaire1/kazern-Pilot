"""Moteur d'éligibilité (spec 3.2, 21.5).

Une seule question : « cet agent peut-il tenir ce poste sur ce créneau ? ».
`evaluer` est une fonction pure sur des données préchargées : rapide, déterministe, testable.
`charger_contextes` précharge en quelques requêtes tout ce qu'il faut pour un lot d'agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from kazern.core.temps import fuseau

APTE, APTE_RESTRICTIONS = "apte", "apte_restrictions"


@dataclass(frozen=True)
class Exigence:
    """Ce que requiert un poste : compétences, permis/habilitations, fonction (pour les restrictions)."""

    libelle: str
    competences: tuple[int, ...] = ()
    titres: tuple[int, ...] = ()
    fonction: str = ""
    noms_titres: tuple[tuple[int, str], ...] = ()  # pour nommer un titre exigé que l'agent n'a pas


@dataclass(frozen=True)
class Verdict:
    eligible: bool
    motifs: tuple[str, ...] = ()
    alertes: tuple[str, ...] = ()

    def __bool__(self):
        return self.eligible


@dataclass
class RegleCompetence:
    id: int
    libelle: str
    duree_validite_mois: int | None
    fmpa_heures: Decimal | None
    fmpa_periode_mois: int
    prerequis: tuple[int, ...] = ()
    titres_requis: tuple[int, ...] = ()
    noms_titres: tuple[tuple[int, str], ...] = ()


@dataclass
class CompetenceDetenue:
    competence_id: int
    obtenue_le: date
    derniere_validation: date
    suspendue: bool = False


@dataclass
class DecisionAptitude:
    statut: str
    decide_le: date
    valide_jusqu_au: date | None
    fonctions_interdites: tuple[str, ...] = ()


@dataclass
class Indisponibilite:
    debut: datetime
    fin: datetime
    libelle: str


@dataclass
class ContexteAgent:
    agent_id: int
    nom: str
    actif: bool = True
    date_sortie: date | None = None
    aptitudes: list[DecisionAptitude] = field(default_factory=list)
    competences: dict[int, CompetenceDetenue] = field(default_factory=dict)
    titres: dict[int, date | None] = field(default_factory=dict)  # type → validité (None = permanente)
    libelles_titres: dict[int, str] = field(default_factory=dict)
    seances: list[tuple[date, Decimal, frozenset[int]]] = field(default_factory=list)
    indisponibilites: list[Indisponibilite] = field(default_factory=list)


# --- États de compétence (spec 3.1) ---------------------------------------------------------

VALIDE, A_MAINTENIR, EXPIREE, SUSPENDUE, NON_DETENUE = "valide", "a_maintenir", "expiree", "suspendue", "non_detenue"
LIBELLES_ETATS = {
    VALIDE: "Valide",
    A_MAINTENIR: "À maintenir",
    EXPIREE: "Expirée",
    SUSPENDUE: "Suspendue",
    NON_DETENUE: "Non détenue",
}


def date_expiration(detenue: CompetenceDetenue, regle: RegleCompetence) -> date | None:
    if not regle.duree_validite_mois:
        return None
    return detenue.derniere_validation + relativedelta(months=regle.duree_validite_mois)


def heures_maintien(ctx: ContexteAgent, regle: RegleCompetence, a_la_date: date) -> Decimal:
    depuis = a_la_date - relativedelta(months=regle.fmpa_periode_mois)
    return sum(
        (heures for jour, heures, comps in ctx.seances if depuis < jour <= a_la_date and regle.id in comps),
        Decimal(0),
    )


def etat_competence(
    ctx: ContexteAgent,
    regle: RegleCompetence,
    regles: dict[int, RegleCompetence],
    a_la_date: date,
    _vus=None,
    *,
    couverture: bool = True,
) -> tuple[str, str]:
    """(état, précision lisible) de la compétence pour l'agent à la date donnée.

    Une compétence que l'agent ne détient pas est « couverte » par une compétence détenue valide qui
    l'a dans ses prérequis, de proche en proche (RF-31, ADR-14) : un chef d'équipe tient l'équipier.
    """
    detenue = ctx.competences.get(regle.id)
    if detenue is None or detenue.obtenue_le > a_la_date:
        if couverture:
            couvrante = _couvrante(ctx, regle, regles, a_la_date)
            if couvrante is not None:
                return couvrante
        return NON_DETENUE, "non détenue"
    if detenue.suspendue:
        return SUSPENDUE, "suspendue"
    expiration = date_expiration(detenue, regle)
    if expiration and expiration < a_la_date:
        return EXPIREE, f"expirée le {expiration:%d/%m/%Y}"
    vus = (_vus or set()) | {regle.id}
    for prerequis_id in regle.prerequis:
        prerequis = regles.get(prerequis_id)
        if prerequis is None or prerequis_id in vus:
            continue
        tenu = ctx.competences.get(prerequis_id)
        if tenu is None or tenu.obtenue_le > a_la_date:
            continue  # prérequis non saisi : la compétence supérieure le vaut (RF-31).
        etat, _ = etat_competence(ctx, prerequis, regles, a_la_date, vus, couverture=False)
        if etat not in (VALIDE, A_MAINTENIR):
            return SUSPENDUE, f"prérequis « {prerequis.libelle} » non valide"
    if regle.fmpa_heures and heures_maintien(ctx, regle, a_la_date) < regle.fmpa_heures:
        return (
            A_MAINTENIR,
            f"FMPA insuffisante ({heures_maintien(ctx, regle, a_la_date):g} h sur {regle.fmpa_heures:g} h)",
        )
    return VALIDE, f"valide jusqu'au {expiration:%d/%m/%Y}" if expiration else "valide"


def prerequis_inclus(regle: RegleCompetence, regles: dict[int, RegleCompetence]) -> set[int]:
    """Fermeture transitive des prérequis : les compétences que `regle` couvre."""
    inclus, a_voir = set(), list(regle.prerequis)
    while a_voir:
        cid = a_voir.pop()
        if cid in inclus or cid == regle.id:
            continue
        inclus.add(cid)
        if cid in regles:
            a_voir.extend(regles[cid].prerequis)
    return inclus


def _couvrante(ctx, regle, regles, a_la_date) -> tuple[str, str] | None:
    """Meilleur état parmi les compétences détenues qui couvrent `regle` (valide d'abord)."""
    meilleur = None
    for cid in ctx.competences:
        superieure = regles.get(cid)
        if superieure is None or cid == regle.id or regle.id not in prerequis_inclus(superieure, regles):
            continue
        etat, _ = etat_competence(ctx, superieure, regles, a_la_date, couverture=False)
        if etat == VALIDE:
            return VALIDE, f"couverte par {superieure.libelle}"
        if etat == A_MAINTENIR and meilleur is None:
            meilleur = (A_MAINTENIR, f"couverte par {superieure.libelle} (à maintenir)")
    return meilleur


# --- Évaluation ----------------------------------------------------------------------------------


def _jour(instant: datetime) -> date:
    return instant.astimezone(fuseau()).date()


def evaluer(
    ctx: ContexteAgent, exigence: Exigence, debut: datetime, fin: datetime, regles: dict[int, RegleCompetence]
) -> Verdict:
    """Compétence valide sur tout le créneau + aptitude + permis + absence d'indisponibilité (spec 3.2)."""
    motifs: list[str] = []
    alertes: list[str] = []
    jour_debut, jour_fin = _jour(debut), _jour(fin)

    if not ctx.actif or (ctx.date_sortie and ctx.date_sortie < jour_fin):
        motifs.append("Hors effectif sur la période")

    # Aptitude : dernière décision prise au plus tard le jour de début. Motifs rédigés pour être
    # compris d'un coup d'œil par le chef qui arme l'engin (RF-32, demande du 12/12).
    decisions = [a for a in ctx.aptitudes if a.decide_le <= jour_debut]
    aptitude = max(decisions, key=lambda a: a.decide_le, default=None)
    if aptitude is None:
        motifs.append("Inapte : aucune décision d'aptitude enregistrée")
    elif aptitude.statut not in (APTE, APTE_RESTRICTIONS):
        motifs.append(f"{LIBELLES_INAPTITUDE.get(aptitude.statut, 'Inapte')} (décision d'aptitude)")
    else:
        if aptitude.valide_jusqu_au and aptitude.valide_jusqu_au < jour_debut:
            motifs.append(f"Inapte : aptitude échue le {aptitude.valide_jusqu_au:%d/%m/%Y} (visite à renouveler)")
        elif aptitude.valide_jusqu_au and aptitude.valide_jusqu_au < jour_fin:
            motifs.append(
                f"Inapte en cours de garde : aptitude valable jusqu'au {aptitude.valide_jusqu_au:%d/%m/%Y} seulement"
            )
        if (
            aptitude.statut == APTE_RESTRICTIONS
            and exigence.fonction
            and exigence.fonction in aptitude.fonctions_interdites
        ):
            motifs.append(f"Inapte à la fonction « {exigence.fonction} » (restriction d'aptitude)")

    # Compétences : valides au début ET à la fin du créneau.
    for competence_id in exigence.competences:
        regle = regles[competence_id]
        etat_debut, precision_debut = etat_competence(ctx, regle, regles, jour_debut)
        if etat_debut in (NON_DETENUE, EXPIREE, SUSPENDUE):
            motifs.append(_motif_competence(regle.libelle, etat_debut, precision_debut))
            continue
        etat_fin, precision_fin = etat_competence(ctx, regle, regles, jour_fin)
        if etat_fin in (EXPIREE, SUSPENDUE, NON_DETENUE):
            detenue = ctx.competences.get(competence_id)
            expiration = date_expiration(detenue, regle) if detenue else None
            motifs.append(
                f"UV « {regle.libelle} » expire le {expiration:%d/%m/%Y}, avant la fin de la garde"
                if expiration
                else _motif_competence(regle.libelle, etat_fin, precision_fin)
            )
        elif A_MAINTENIR in (etat_debut, etat_fin):
            alertes.append(f"{regle.libelle} : {precision_debut if etat_debut == A_MAINTENIR else precision_fin}")
        for titre_id in regle.titres_requis:
            if titre_id not in exigence.titres:
                _controler_titre(ctx, titre_id, jour_fin, motifs, dict(regle.noms_titres).get(titre_id, ""))

    for titre_id in exigence.titres:
        _controler_titre(ctx, titre_id, jour_fin, motifs, dict(exigence.noms_titres).get(titre_id, ""))

    for indispo in sorted(ctx.indisponibilites, key=lambda i: (i.debut, i.fin, i.libelle)):
        if indispo.debut < fin and indispo.fin > debut:
            motifs.append(f"Indisponible : {indispo.libelle}")

    return Verdict(eligible=not motifs, motifs=tuple(dict.fromkeys(motifs)), alertes=tuple(dict.fromkeys(alertes)))


LIBELLES_INAPTITUDE = {"inapte_temp": "Inapte temporaire", "inapte_def": "Inapte définitif"}


def _motif_competence(libelle: str, etat: str, precision: str) -> str:
    """« N'a pas l'UV « X » », « UV « X » expirée le … », « UV « X » suspendue »."""
    if etat == NON_DETENUE:
        return f"N'a pas l'UV « {libelle} »"
    if precision.startswith("prérequis"):
        return f"UV « {libelle} » inutilisable : {precision}"
    return f"UV « {libelle} » {precision}"


def _controler_titre(ctx: ContexteAgent, titre_id: int, jour_fin: date, motifs: list[str], nom: str = "") -> None:
    libelle = ctx.libelles_titres.get(titre_id) or nom or "permis requis"
    if titre_id not in ctx.titres:
        motifs.append(f"N'a pas le titre « {libelle} »")
    elif ctx.titres[titre_id] is not None and ctx.titres[titre_id] < jour_fin:
        motifs.append(f"Titre « {libelle} » expiré le {ctx.titres[titre_id]:%d/%m/%Y}")
