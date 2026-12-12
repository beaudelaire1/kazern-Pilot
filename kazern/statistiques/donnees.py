"""Séries des graphiques statistiques, pour un centre et une période (spec P2.2).

Chaque fonction rend un `Graphique` prêt à dessiner et à exporter ; le nombre de requêtes
ne dépend pas du nombre de lignes (chargements groupés, agrégation en Python).
Les aptitudes ne sortent qu'en trois états agrégés (apte, inapte, sans décision valide) :
le détail médical reste réservé au référent aptitude.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django.utils import timezone

from kazern.competences.selectors import charger_contextes
from kazern.personnel import espace
from kazern.personnel.models import Statut, StatutAptitude
from kazern.personnel.selectors import agents_du_cis

from .graphiques import Graphique, Serie

MOIS_COURTS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
JOURS_COURTS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
TRANCHES = 8  # tranches de 3 heures

PERIODES = {
    "30j": "30 derniers jours",
    "3m": "3 derniers mois",
    "12m": "12 derniers mois",
    "annee": "Année en cours",
    "perso": "Dates choisies",
}


@dataclass(frozen=True)
class Periode:
    cle: str
    debut: date
    fin: date

    @property
    def libelle(self) -> str:
        return f"du {self.debut:%d/%m/%Y} au {self.fin:%d/%m/%Y}"

    def mois(self) -> list[date]:
        courant, liste = self.debut.replace(day=1), []
        while courant <= self.fin:
            liste.append(courant)
            courant += relativedelta(months=1)
        return liste


def _date(texte: str | None) -> date | None:
    try:
        return date.fromisoformat(texte) if texte else None
    except ValueError:
        return None


def periode_demandee(parametres, aujourd_hui: date | None = None) -> Periode:
    """Période du filtre commun : préréglage, ou dates choisies (bornées à 3 ans, remises dans l'ordre)."""
    aujourd_hui = aujourd_hui or timezone.localdate()
    cle = parametres.get("periode") or "12m"
    if cle == "perso":
        debut, fin = _date(parametres.get("debut")), _date(parametres.get("fin"))
        if debut and fin:
            debut, fin = min(debut, fin), max(debut, fin)
            return Periode("perso", max(debut, fin - timedelta(days=3 * 366)), fin)
        cle = "12m"
    debuts = {
        "30j": aujourd_hui - timedelta(days=29),
        "3m": (aujourd_hui - relativedelta(months=2)).replace(day=1),
        "annee": aujourd_hui.replace(month=1, day=1),
    }
    debut = debuts.get(cle, (aujourd_hui - relativedelta(months=11)).replace(day=1))
    return Periode(cle if cle in debuts else "12m", debut, aujourd_hui)


def _libelle_mois(m: date, plusieurs_annees: bool) -> str:
    return f"{MOIS_COURTS[m.month - 1]} {m:%y}" if plusieurs_annees else MOIS_COURTS[m.month - 1]


def _categories_mois(periode: Periode) -> tuple[list[date], list[str]]:
    mois = periode.mois()
    plusieurs = len({m.year for m in mois}) > 1
    return mois, [_libelle_mois(m, plusieurs) for m in mois]


def _parts(compte: Counter, cles) -> list[float]:
    total = sum(compte[c] for c in cles)
    return [round(100 * compte[c] / total, 1) if total else 0 for c in cles]


# --- Effectifs (à la fin de la période) ---------------------------------------------------------


def _agents(cis, jour):
    return list(agents_du_cis([cis.pk], jour).filter(actif=True))


def _grades(agents) -> list[tuple[object, str]]:
    vus = {}
    for a in agents:
        cle = a.grade_id or 0
        vus.setdefault(cle, (a.grade.ordre if a.grade else 999, a.grade.libelle if a.grade else "Sans grade"))
    return sorted(vus.items(), key=lambda x: x[1])


def effectif_par_statut(cis, periode: Periode, agents=None) -> Graphique:
    agents = agents if agents is not None else _agents(cis, periode.fin)
    grades = _grades(agents)
    statuts = list(Statut)
    compte = Counter(((a.grade_id or 0), a.statut) for a in agents)
    return Graphique(
        cle="effectif-statut",
        titre="Effectif par grade et par statut",
        description=f"Agents actifs affectés au centre le {periode.fin:%d/%m/%Y}, grade par grade, "
        f"répartis entre professionnels, volontaires et personnels administratifs. Total : {len(agents)}.",
        categories=[libelle for _, (_, libelle) in grades],
        series=[Serie(s.label, [compte[(g, s.value)] for g, _ in grades]) for s in statuts],
        horizontal=True,
        titre_categories="Grade",
    )


def effectif_par_aptitude(cis, periode: Periode, agents=None) -> Graphique:
    agents = agents if agents is not None else _agents(cis, periode.fin)
    grades = _grades(agents)
    jour = periode.fin
    contextes = charger_contextes([a.id for a in agents])
    etats = ("Apte", "Inapte", "Sans décision valide")
    compte = Counter()
    for a in agents:
        decision = espace._aptitude_courante(contextes[a.id], jour)
        if decision is None or (decision.valide_jusqu_au and decision.valide_jusqu_au < jour):
            etat = etats[2]
        elif decision.statut in (StatutAptitude.INAPTE_TEMPORAIRE, StatutAptitude.INAPTE_DEFINITIF):
            etat = etats[1]
        else:
            etat = etats[0]
        compte[(a.grade_id or 0, etat)] += 1
    return Graphique(
        cle="effectif-aptitude",
        titre="Effectif par grade et par aptitude",
        description=f"Aptitude opérationnelle en cours le {jour:%d/%m/%Y}, grade par grade. "
        "« Apte » inclut l'aptitude avec restrictions ; aucun détail médical n'est montré.",
        categories=[libelle for _, (_, libelle) in grades],
        series=[Serie(e, [compte[(g, e)] for g, _ in grades]) for e in etats],
        horizontal=True,
        titre_categories="Grade",
    )


# --- Activité opérationnelle ---------------------------------------------------------------------


def _interventions(cis, periode: Periode):
    from kazern.registre import services as registre

    a, b = registre.periode(periode.debut, periode.fin)
    from kazern.registre.models import Intervention

    return list(
        registre.interventions_validees(Intervention.objects.filter(cis=cis, alerte__gte=a, alerte__lt=b)).only(
            "alerte", "nature"
        )
    )


def _natures():
    from kazern.registre.models import Nature

    return list(Nature)


def activite_mensuelle(cis, periode: Periode, interventions=None) -> Graphique:
    interventions = interventions if interventions is not None else _interventions(cis, periode)
    mois, libelles = _categories_mois(periode)
    compte = Counter((timezone.localtime(i.alerte).date().replace(day=1), i.nature) for i in interventions)
    return Graphique(
        cle="activite-mensuelle",
        titre="Activité mensuelle",
        description=f"Interventions validées par mois et par nature, {periode.libelle}. "
        f"Total : {len(interventions)}. Seuls les rapports verrouillés sont comptés.",
        categories=libelles,
        series=[Serie(n.label, [compte[(m, n.value)] for m in mois]) for n in _natures()],
        titre_categories="Mois",
    )


def interventions_par_tranche(cis, periode: Periode, interventions=None) -> Graphique:
    interventions = interventions if interventions is not None else _interventions(cis, periode)
    pas = 24 // TRANCHES
    compte = Counter((timezone.localtime(i.alerte).hour // pas, i.nature) for i in interventions)
    return Graphique(
        cle="interventions-tranche",
        titre="Interventions par tranche horaire",
        description=f"Heure d'alerte des interventions validées, par tranche de {pas} heures et par nature, "
        f"{periode.libelle}.",
        categories=[f"{t * pas}-{(t + 1) * pas} h" for t in range(TRANCHES)],
        series=[Serie(n.label, [compte[(t, n.value)] for t in range(TRANCHES)]) for n in _natures()],
        titre_categories="Tranche horaire",
    )


# --- Confirmations, vérifications, disponibilités -----------------------------------------------


def taux_confirmation(cis, periode: Periode) -> Graphique:
    from kazern.planning.models import Confirmation
    from kazern.registre.services import periode as bornes

    # Jusqu'à la fin du dernier mois : les gardes à venir de ce mois ont déjà leurs demandes.
    a, b = bornes(periode.debut, periode.fin.replace(day=1) + relativedelta(months=1) - timedelta(days=1))
    mois, libelles = _categories_mois(periode)
    etats = list(Confirmation.Etat)
    par_mois = {m: Counter() for m in mois}
    for debut, etat in Confirmation.objects.filter(creneau__planning__cis=cis, debut__gte=a, debut__lt=b).values_list(
        "debut", "etat"
    ):
        par_mois.setdefault(timezone.localtime(debut).date().replace(day=1), Counter())[etat] += 1
    total = sum(sum(c.values()) for c in par_mois.values())
    confirmees = sum(c[Confirmation.Etat.CONFIRMEE] for c in par_mois.values())
    taux = f"{round(100 * confirmees / total)} %" if total else "sans objet"
    parts = [_parts(par_mois[m], [e.value for e in etats]) for m in mois]
    return Graphique(
        cle="taux-confirmation",
        titre="Taux de confirmation des gardes",
        description=f"Répartition des demandes de confirmation par état et par mois de garde, {periode.libelle} "
        "(gardes à venir du dernier mois comprises). "
        f"{total} demandes, taux de confirmation global : {taux}.",
        categories=libelles,
        series=[Serie(e.label, [p[k] for p in parts]) for k, e in enumerate(etats)],
        unite=" %",
        maximum=100,
        entiers=False,
        titre_categories="Mois",
    )


def taux_verification(cis, periode: Periode) -> Graphique:
    from kazern.verifications.models import Fiche

    mois, libelles = _categories_mois(periode)
    fin = min(periode.fin, timezone.localdate())
    par_mois = {m: Counter() for m in mois}
    for prevue, statut in (
        Fiche.objects.filter(cis=cis, prevue_le__range=(periode.debut, fin))
        .exclude(statut=Fiche.Statut.ANNULEE)
        .values_list("prevue_le", "statut")
    ):
        par_mois[prevue.replace(day=1)][statut == Fiche.Statut.SIGNEE] += 1
    total = sum(sum(c.values()) for c in par_mois.values())
    faites = sum(c[True] for c in par_mois.values())
    taux = f"{round(100 * faites / total)} %" if total else "sans objet"
    parts = [_parts(par_mois[m], [True, False]) for m in mois]
    return Graphique(
        cle="taux-verification",
        titre="Taux de vérification des engins",
        description=f"Part des fiches de vérification prévues qui ont été signées, par mois, {periode.libelle}. "
        f"{total} fiches prévues, taux global : {taux}.",
        categories=libelles,
        series=[Serie("Signées", [p[0] for p in parts]), Serie("Non faites", [p[1] for p in parts])],
        unite=" %",
        maximum=100,
        entiers=False,
        titre_categories="Mois",
    )


def disponibilites_par_creneau(cis, periode: Periode) -> Graphique:
    """Moyenne d'agents disponibles par jour de semaine : une série par créneau type, une pour les plages
    (jour, nuit, heures choisies) et une pour l'astreinte."""
    from kazern.planning.models import Disponibilite, ModeleCreneau

    compte = Counter()
    for jour_semaine, modele_id, nature in Disponibilite.objects.filter(
        cis=cis, jour__range=(periode.debut, periode.fin)
    ).values_list("jour__week_day", "modele_id", "nature"):
        cle = "astreinte" if nature == "astreinte" else (modele_id or "plage")
        compte[(jour_semaine, cle)] += 1
    noms = {m.pk: m.libelle for m in ModeleCreneau.objects.filter(cis=cis).order_by("ordre", "pk")}
    cles = [*noms, "plage", "astreinte"]
    libelles = {**noms, "plage": "Plages de jour, de nuit ou libres", "astreinte": "Astreinte"}
    jours = Counter()
    courant = periode.debut
    while courant <= periode.fin:
        jours[courant.weekday()] += 1
        courant += timedelta(days=1)

    def moyenne(jour_semaine: int, cle) -> float:
        # week_day de PostgreSQL via Django : 1 = dimanche ... 7 = samedi.
        django_jour = (jour_semaine + 1) % 7 + 1
        return round(compte[(django_jour, cle)] / jours[jour_semaine], 1) if jours[jour_semaine] else 0

    series = [Serie(libelles[c], [moyenne(j, c) for j in range(7)]) for c in cles]
    utiles = [s for s in series if any(s.valeurs)]
    return Graphique(
        cle="disponibilites-creneau",
        titre="Disponibilités par jour et par créneau",
        description=f"Nombre moyen d'agents disponibles par jour de la semaine et par créneau, {periode.libelle}."
        + (f" Série : {utiles[0].libelle}." if len(utiles) == 1 else ""),
        categories=list(JOURS_COURTS),
        series=series,
        empile=False,
        entiers=False,
        titre_categories="Jour",
    )
