"""Tableau de bord aptitude du référent SSSM (P8).

Seul le référent aptitude voit ce tableau : décisions en cours, restrictions (fonctions interdites)
et postes qu'elles touchent, inaptitudes temporaires et leur fin, échéances de visite, convocations
à envoyer et historique des décisions. Jamais de diagnostic : la base n'en contient pas (spec 2.2).
Chaque bloc est calculé en un nombre fixe de requêtes, quel que soit l'effectif.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.utils import timezone

from kazern.materiel.models import Engin, PosteArmement, StatutEngin
from kazern.personnel.models import Aptitude, StatutAptitude
from kazern.statistiques.graphiques import Graphique, Serie

from . import visites
from .models import VisiteMedicale

HORIZON_A_VENIR = 60
HISTORIQUE = 12
MOIS_ECHEANCES = 6
SANS_DECISION = "Sans décision valide"
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


@dataclass
class Restriction:
    agent: object
    aptitude: Aptitude
    fonctions: list[str]
    postes: list[str]  # postes d'armement du centre que ces fonctions interdisent


@dataclass
class Inaptitude:
    agent: object
    aptitude: Aptitude
    fin: date | None  # fin de validité de la décision : date de la visite de reprise attendue
    jours: int | None

    @property
    def etat(self) -> tuple[str, str]:
        if self.jours is None:
            return "attente", "Fin à fixer"
        if self.jours < 0:
            return "alerte", "Reprise dépassée"
        return "attente", f"J-{self.jours}"


@dataclass
class SyntheseAptitude:
    effectif: int
    suivi: list = field(default_factory=list)
    echues: list = field(default_factory=list)
    a_venir: list = field(default_factory=list)
    restrictions: list[Restriction] = field(default_factory=list)
    inaptes_temporaires: list[Inaptitude] = field(default_factory=list)
    inaptes_definitifs: list[Inaptitude] = field(default_factory=list)
    convocations: list = field(default_factory=list)  # rendez-vous sans convocation diffusée
    historique: list = field(default_factory=list)
    vma_annee: int = 0
    repartition: Graphique | None = None
    echeances: Graphique | None = None

    @property
    def part_aptes(self) -> int | None:
        """Part des agents aptes (avec ou sans restriction) sous une décision valide, en %."""
        if not self.effectif:
            return None
        aptes = sum(
            1
            for s in self.suivi
            if s.aptitude is not None
            and s.aptitude.statut in (StatutAptitude.APTE, StatutAptitude.APTE_RESTRICTIONS)
            and s.categorie != visites.ECHUE
        )
        return round(100 * aptes / self.effectif)


def _postes_par_fonction(cis) -> dict[str, list[str]]:
    """Postes d'armement des types d'engins présents au centre, par fonction (1 requête)."""
    types = Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME).values("type_id")
    postes: dict[str, list[str]] = {}
    for poste in PosteArmement.objects.filter(type_engin_id__in=types).select_related("type_engin"):
        postes.setdefault(poste.fonction, []).append(f"{poste.type_engin.code} — {poste.libelle}")
    return postes


def _mois_suivants(jour: date, nombre: int) -> list[date]:
    debut, mois = jour.replace(day=1), []
    for _ in range(nombre):
        mois.append(debut)
        debut = (debut + timedelta(days=32)).replace(day=1)
    return mois


def synthese(cis, agents, jour: date | None = None) -> SyntheseAptitude:
    jour = jour or timezone.localdate()
    agents = list(agents)
    ids = [a.id for a in agents]
    dernieres: dict[int, Aptitude] = {}
    for aptitude in Aptitude.objects.filter(agent_id__in=ids, decide_le__lte=jour).order_by(
        "agent_id", "-decide_le", "-saisi_le"
    ):
        dernieres.setdefault(aptitude.agent_id, aptitude)
    suivi = visites.suivi(agents, jour, dernieres=dernieres)
    resultat = SyntheseAptitude(effectif=len(agents), suivi=suivi)
    resultat.echues = [s for s in suivi if s.categorie == visites.ECHUE]
    resultat.a_venir = sorted(
        (s for s in suivi if s.categorie in (visites.SOUS_30, visites.SOUS_60)), key=lambda s: s.echeance
    )

    postes = _postes_par_fonction(cis)
    for agent in agents:
        aptitude = dernieres.get(agent.id)
        if aptitude is None:
            continue
        fin = aptitude.valide_jusqu_au
        jours = (fin - jour).days if fin else None
        if aptitude.statut == StatutAptitude.APTE_RESTRICTIONS:
            fonctions = list(aptitude.fonctions_interdites or [])
            touches = sorted({p for f in fonctions for p in postes.get(f, [])})
            resultat.restrictions.append(Restriction(agent, aptitude, fonctions, touches))
        elif aptitude.statut == StatutAptitude.INAPTE_TEMPORAIRE:
            resultat.inaptes_temporaires.append(Inaptitude(agent, aptitude, fin, jours))
        elif aptitude.statut == StatutAptitude.INAPTE_DEFINITIF:
            resultat.inaptes_definitifs.append(Inaptitude(agent, aptitude, fin, jours))
    resultat.restrictions.sort(key=lambda r: r.agent.nom)
    resultat.inaptes_temporaires.sort(key=lambda i: (i.fin is None, i.fin or jour))

    resultat.convocations = [
        v
        for v in VisiteMedicale.objects.filter(
            cis=cis, etat=VisiteMedicale.Etat.PLANIFIEE, rendez_vous__gte=timezone.now()
        )
        .select_related("agent", "convocation")
        .order_by("rendez_vous")
        if v.convocation is None or v.convocation.etat not in ("diffuse", "archive")
    ]
    resultat.historique = list(
        Aptitude.objects.filter(agent_id__in=ids)
        .select_related("agent", "saisi_par")
        .order_by("-saisi_le")[:HISTORIQUE]
    )
    resultat.vma_annee = VisiteMedicale.objects.filter(
        cis=cis,
        nature=VisiteMedicale.Nature.PERIODIQUE,
        etat=VisiteMedicale.Etat.REALISEE,
        rendez_vous__year=jour.year,
    ).count()
    resultat.repartition = _repartition(suivi)
    resultat.echeances = _echeances(suivi, jour)
    return resultat


def _repartition(suivi) -> Graphique:
    libelles = [libelle for _, libelle in StatutAptitude.choices] + [SANS_DECISION]
    compte = Counter()
    for s in suivi:
        valide = s.aptitude is not None and s.categorie != visites.ECHUE
        compte[StatutAptitude(s.aptitude.statut).label if valide else SANS_DECISION] += 1
    return Graphique(
        cle="aptitude-repartition",
        titre="Décisions d'aptitude en cours",
        description="Nombre d'agents du centre par décision valide aujourd'hui. "
        "Une décision expirée ou sans visite à jour compte comme « sans décision valide ».",
        categories=libelles,
        series=[Serie("Agents", [compte[libelle] for libelle in libelles])],
        horizontal=True,
        titre_categories="Décision",
    )


def _echeances(suivi, jour: date) -> Graphique:
    mois = _mois_suivants(jour, MOIS_ECHEANCES)
    categories = ["Échues"] + [f"{MOIS[m.month - 1]} {m:%y}" for m in mois]
    planifiees, a_planifier = [0] * len(categories), [0] * len(categories)
    for s in suivi:
        if s.categorie == visites.ECHUE:
            rang = 0
        elif s.echeance is not None and s.echeance.replace(day=1) in mois:
            rang = 1 + mois.index(s.echeance.replace(day=1))
        else:
            continue
        (planifiees if s.planifiee else a_planifier)[rang] += 1
    return Graphique(
        cle="aptitude-echeances",
        titre="Échéances de visite",
        description=f"Visites échues puis échéances des {MOIS_ECHEANCES} prochains mois, "
        "selon qu'un rendez-vous est déjà pris ou non.",
        categories=categories,
        series=[Serie("Rendez-vous pris", planifiees), Serie("À planifier", a_planifier)],
        titre_categories="Mois",
    )
