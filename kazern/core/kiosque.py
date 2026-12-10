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
    creneau: object
    confirmees: int = 0
    en_attente: int = 0
    refusees: int = 0

    @property
    def etat(self) -> tuple[str, str]:
        if self.refusees:
            return "alerte", f"{self.refusees} refus"
        if self.en_attente:
            return "attente", f"{self.en_attente} en attente"
        return "ok", "Tous confirmés"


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
    from kazern.planning.models import Confirmation, Creneau, Planning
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
    for creneau_id, etat in Confirmation.objects.filter(creneau__in=a_venir).values_list("creneau_id", "etat"):
        ligne = comptes[creneau_id]
        if etat == Confirmation.Etat.CONFIRMEE:
            ligne.confirmees += 1
        elif etat == Confirmation.Etat.ATTENTE:
            ligne.en_attente += 1
        elif etat in (Confirmation.Etat.REFUSEE, Confirmation.Etat.NON_CONFIRMEE):
            ligne.refusees += 1
    resultat.prochaines = list(comptes.values())
    return resultat


def _etats_visibles(planning_model):
    return [e for e in planning_model.Etat.values if e != planning_model.Etat.BROUILLON]
