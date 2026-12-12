"""Écran de remise en mode kiosque (spec 7.5) : lecture seule, rafraîchi périodiquement, typographie XXL.

Garde en cours par engin, engins indisponibles, vérifications du jour, consignes, confirmations des prochaines
gardes. Aucune information d'intervention en cours (Kazern Pilot n'en détient pas). Seuls les plannings publiés
sont montrés : un brouillon n'est pas affiché au centre.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

REFRESH_SECONDES = 60
JOURS_CONFIRMATIONS = 3
HEURES_CONSIGNES = 72


@dataclass
class GardeEnCours:
    creneau: object
    engins: list
    renforts: list


@dataclass
class ProchaineGarde:
    """Confirmations d'une garde à venir, rapportées aux affectations actuelles (T49, A19).

    Une affectation sans demande émise n'est pas une confirmation : « Tous confirmés » n'apparaît que si
    chaque agent affecté a confirmé. Un refus libère le poste (affectation supprimée) mais reste compté.
    """

    creneau: object
    affectes: int = 0
    confirmees: int = 0
    en_attente: int = 0
    refusees: int = 0

    @property
    def sans_demande(self) -> int:
        return max(self.affectes - self.confirmees - self.en_attente, 0)

    @property
    def etat(self) -> tuple[str, str]:
        if self.refusees:
            return "alerte", f"{self.refusees} refus"
        if not self.affectes:
            return "inactif", "Aucun agent affecté"
        if self.en_attente:
            return "attente", f"{self.en_attente} en attente"
        if self.sans_demande:
            return (
                "a_faire",
                f"{self.sans_demande} demande{'s' if self.sans_demande > 1 else ''} non émise{'s' if self.sans_demande > 1 else ''}",
            )
        return "ok", "Tous confirmés"

    @property
    def detail(self) -> str:
        return f"{self.confirmees}/{self.affectes} confirmé{'s' if self.confirmees > 1 else ''}"


@dataclass
class Ecran:
    cis: object
    maintenant: object
    gardes: list[GardeEnCours] = field(default_factory=list)
    indisponibles: list = field(default_factory=list)
    verifications_faites: int = 0
    verifications_a_faire: list = field(default_factory=list)
    consignes: list = field(default_factory=list)
    prochaines: list[ProchaineGarde] = field(default_factory=list)


def ecran(cis) -> Ecran:
    from kazern.materiel.models import Engin, StatutEngin
    from kazern.planning.models import AffectationGarde, Confirmation, Creneau, Planning
    from kazern.planning.selectors import armement
    from kazern.registre.models import EvenementMainCourante
    from kazern.verifications.models import Fiche

    maintenant = timezone.now()
    jour = timezone.localdate()
    resultat = Ecran(cis=cis, maintenant=maintenant)
    publies = Creneau.objects.filter(planning__cis=cis, planning__etat__in=_etats_visibles(Planning))
    for creneau in publies.filter(debut__lte=maintenant, fin__gt=maintenant).select_related("modele"):
        engins, renforts = armement(creneau)
        resultat.gardes.append(GardeEnCours(creneau, engins, renforts))
    resultat.indisponibles = list(
        Engin.objects.filter(cis=cis, statut__in=[StatutEngin.MAINTENANCE, StatutEngin.INDISPONIBLE])
        .select_related("type")
        .order_by("ordre", "indicatif")
    )
    fiches = Fiche.objects.filter(cis=cis, prevue_le=jour).exclude(statut=Fiche.Statut.ANNULEE)
    resultat.verifications_faites = fiches.filter(statut=Fiche.Statut.SIGNEE).count()
    resultat.verifications_a_faire = list(
        fiches.filter(statut=Fiche.Statut.A_FAIRE).select_related("engin", "version__gabarit").order_by("echeance")
    )
    resultat.consignes = list(
        EvenementMainCourante.objects.filter(
            cis=cis,
            categorie=EvenementMainCourante.Categorie.CONSIGNE,
            horodatage__gte=maintenant - timedelta(hours=HEURES_CONSIGNES),
        ).order_by("-horodatage")[:5]
    )
    a_venir = list(
        publies.filter(debut__gt=maintenant, debut__lt=maintenant + timedelta(days=JOURS_CONFIRMATIONS))
        .select_related("modele")
        .order_by("debut")[:6]
    )
    comptes = {c.pk: ProchaineGarde(c) for c in a_venir}
    actuelles = dict(AffectationGarde.objects.filter(creneau__in=a_venir).values_list("pk", "creneau_id"))
    for creneau_id in actuelles.values():
        comptes[creneau_id].affectes += 1
    # Dernier état connu par affectation actuelle ; les refus (affectation supprimée) comptent par créneau.
    derniere = {}
    for affectation_id, creneau_id, etat in (
        Confirmation.objects.filter(creneau__in=a_venir)
        .order_by("demandee_le", "pk")
        .values_list("affectation_id", "creneau_id", "etat")
    ):
        if etat in (Confirmation.Etat.REFUSEE, Confirmation.Etat.NON_CONFIRMEE):
            comptes[creneau_id].refusees += 1
        elif affectation_id in actuelles:
            derniere[affectation_id] = etat
    for affectation_id, etat in derniere.items():
        ligne = comptes[actuelles[affectation_id]]
        if etat == Confirmation.Etat.CONFIRMEE:
            ligne.confirmees += 1
        elif etat == Confirmation.Etat.ATTENTE:
            ligne.en_attente += 1
    resultat.prochaines = list(comptes.values())
    return resultat


def _etats_visibles(planning_model):
    return [e for e in planning_model.Etat.values if e != planning_model.Etat.BROUILLON]
