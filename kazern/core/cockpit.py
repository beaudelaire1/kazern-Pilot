"""Poste de pilotage du chef de centre (P6) : la situation du centre, sans geste de terrain.

Le chef de centre ne pose pas de garde et ne fait pas de vérification depuis son accueil : il voit
le POJ du jour et des 7 jours suivants, l'état des engins, les alertes, les indicateurs et leur
tendance, les demandes qui l'attendent, et accède en un clic aux écrans de décision.
Chaque bloc est calculé en un nombre fixe de requêtes, quel que soit l'effectif.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from kazern.core.temps import fuseau

JOURS_POJ = 8  # aujourd'hui et les 7 jours suivants


@dataclass
class CasePOJ:
    code: str
    libelle: str
    etat: str  # ok, alerte, inactif
    manque: int = 0
    details: list[str] = field(default_factory=list)


@dataclass
class JourPOJ:
    jour: object
    cases: list[CasePOJ] = field(default_factory=list)

    @property
    def manque(self) -> int:
        return sum(c.manque for c in self.cases)


@dataclass
class Action:
    libelle: str
    icone: str
    url: str
    aide: str = ""


def _url(nom, *args, cis=None) -> str:
    return reverse(nom, args=args) + (f"?cis={cis.pk}" if cis is not None else "")


def tendance(actuel, precedent, unite: str = "", points: bool = False) -> tuple[str, str]:
    """(texte, sens) : « +4 pts sur la période précédente », sens hausse, baisse ou stable."""
    if actuel is None or precedent is None:
        return "", ""
    ecart = round(actuel - precedent)
    if ecart == 0:
        return "stable par rapport à la période précédente", "stable"
    suffixe = " pts" if points else (f" {unite}" if unite else "")
    return f"{ecart:+d}{suffixe} par rapport à la période précédente", "hausse" if ecart > 0 else "baisse"


def poj(cis) -> tuple[list[JourPOJ], bool]:
    """Couverture POJ jour par jour : chaque créneau, tenu ou non, avec les types d'engins en manque (4 requêtes)."""
    from kazern.planning.models import Creneau, ObjectifPOJ
    from kazern.planning.selectors import couverture_poj

    aujourd_hui = timezone.localdate()
    tz = fuseau()
    debut = datetime.combine(aujourd_hui, datetime.min.time(), tzinfo=tz)
    creneaux = list(
        Creneau.objects.filter(planning__cis=cis, debut__gte=debut, debut__lt=debut + timedelta(days=JOURS_POJ))
        .select_related("modele")
        .order_by("debut", "modele__ordre")
    )
    objectifs = list(ObjectifPOJ.objects.filter(cis=cis, actif=True).select_related("type_engin"))
    a_des_objectifs = bool(objectifs)
    par_creneau = {}
    for ligne in couverture_poj(cis.pk, creneaux, objectifs) if a_des_objectifs else []:
        par_creneau.setdefault(ligne.creneau.pk, []).append(ligne)
    jours = {aujourd_hui + timedelta(days=i): JourPOJ(aujourd_hui + timedelta(days=i)) for i in range(JOURS_POJ)}
    for creneau in creneaux:
        lignes = par_creneau.get(creneau.pk, [])
        manque = sum(x.manque for x in lignes)
        jour = jours.get(creneau.debut.astimezone(tz).date())
        if jour is None:
            continue
        jour.cases.append(
            CasePOJ(
                creneau.modele.code,
                creneau.modele.libelle,
                ("alerte" if manque else "ok") if lignes else "inactif",
                manque,
                [f"{x.type_engin.code} : {x.affectes}/{x.attendu}" for x in lignes if x.manque],
            )
        )
    return list(jours.values()), a_des_objectifs


def actions(cis) -> list[Action]:
    return [
        Action("Statistiques", "statistiques", _url("statistiques:index", cis=cis), "Effectifs, activité, taux"),
        Action("Planning du mois", "calendrier", _url("planning:calendrier", cis=cis), "Relire et publier"),
        Action("POJ", "poj", _url("parametrage:liste", "poj", cis=cis), "Effectifs minimaux par type d'engin"),
        Action(
            "Désigner un chef", "identite", _url("parametrage:liste", "chefs", cis=cis), "Chefs de garde et d'agrès"
        ),
        Action("Rédiger un document", "document", _url("documents:nouveau"), "Note de service, convocation"),
        Action("Qui est qui", "message", _url("personnel:qui_est_qui", cis=cis), "Organigramme et contacts"),
    ]


def engins(cis):
    """(disponibles, indisponibles) : engins non réformés du centre (1 requête)."""
    from kazern.materiel.models import Engin, StatutEngin

    tous = list(
        Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME).select_related("type").order_by("ordre")
    )
    return (
        [e for e in tous if e.statut == StatutEngin.EN_SERVICE],
        [e for e in tous if e.statut != StatutEngin.EN_SERVICE],
    )


def taux_verification(cis, debut, fin) -> int | None:
    """Part des fiches prévues sur [début, fin] qui sont signées (1 requête)."""
    from django.db.models import Count, Q

    from kazern.verifications.models import Fiche

    compte = (
        Fiche.objects.filter(cis=cis, prevue_le__range=(debut, fin))
        .exclude(statut=Fiche.Statut.ANNULEE)
        .aggregate(total=Count("pk"), signees=Count("pk", filter=Q(statut=Fiche.Statut.SIGNEE)))
    )
    return round(100 * compte["signees"] / compte["total"]) if compte["total"] else None


def demandes(cis) -> list[tuple[str, int, str]]:
    """(libellé, nombre, lien) des demandes qui attendent le centre (4 requêtes)."""
    from kazern.personnel.models import DemandeRectification
    from kazern.planning.models import Echange
    from kazern.registre.models import Rapport
    from kazern.rh.models import DemandeTenue

    echanges = Echange.objects.filter(affectation__creneau__planning__cis=cis, etat=Echange.Etat.ACCEPTE).count()
    tenues = DemandeTenue.objects.filter(cis=cis, etat=DemandeTenue.Etat.DEMANDEE).count()
    rectifications = (
        DemandeRectification.objects.filter(agent__affectations__cis=cis, etat=DemandeRectification.Etat.OUVERTE)
        .distinct()
        .count()
    )
    rapports = Rapport.objects.filter(intervention__cis=cis, statut=Rapport.Statut.A_VALIDER).count()
    return [
        ("Échanges et remplacements à valider", echanges, _url("planning:echanges", cis=cis)),
        ("Rapports d'intervention à valider", rapports, _url("registre:a_valider", cis=cis)),
        ("Demandes d'habillement", tenues, _url("rh:demandes")),
        ("Demandes de rectification de données", rectifications, _url("personnel:demandes")),
    ]
