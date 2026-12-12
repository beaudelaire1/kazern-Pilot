"""Tâches planifiées du personnel."""

from celery import shared_task
from django.urls import reverse
from django.utils import timezone

from kazern.comptes.models import Habilitation, Role
from kazern.notifications.services import notifier
from kazern.organisation.models import CIS
from kazern.organisation.selectors import valeur_parametre
from kazern.organisation.valeurs_par_defaut import defaut

from . import services
from .selectors import agents_du_cis, echeances


@shared_task
def desactiver_sortants() -> int:
    return services.desactiver_sortants()


@shared_task
def alerter_echeances() -> int:
    """Notifications à l'agent et aux gestionnaires RH à 90, 60 et 30 jours (paliers paramétrables, spec 2.4)."""
    jour = timezone.localdate()
    total = 0
    for cis in CIS.objects.filter(actif=True).select_related("groupement"):
        paliers = sorted(
            valeur_parametre("echeances.paliers_jours", cis, jour, defaut=defaut("echeances.paliers_jours")),
            reverse=True,
        )
        gestionnaires = [
            h.utilisateur
            for h in Habilitation.objects.filter(role=Role.GESTIONNAIRE_RH).select_related("utilisateur")
            if h.cis_id == cis.id or h.groupement_id == cis.groupement_id or h.sdis_id == cis.groupement.sdis_id
        ]
        for echeance in echeances(agents_du_cis([cis.id]), horizon_jours=max(paliers), a_la_date=jour):
            palier = next((p for p in reversed(paliers) if echeance["jours"] <= p), None)
            if palier is None:
                continue
            agent = echeance["agent"]
            titre = f"Échéance à {palier} jours : {echeance['libelle']}"
            message = f"{agent.nom_complet} — {echeance['libelle']} le {echeance['date']:%d/%m/%Y}."
            cle = f"echeance:{agent.pk}:{echeance['nature']}:{echeance['libelle']}:{echeance['date']}:{palier}"
            lien = reverse("personnel:fiche", args=[agent.uid])
            destinataires = [*gestionnaires, agent.utilisateur]
            total += len(notifier(destinataires, titre, message, categorie="echeance", lien=lien, cle_unicite=cle))
    return total
