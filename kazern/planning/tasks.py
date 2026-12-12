"""Tâches planifiées du planning (spec 4.2, 4.5)."""

from celery import shared_task

from . import services


@shared_task
def verrouiller_plannings_termines() -> int:
    return services.verrouiller_plannings_termines()


@shared_task
def relancer_disponibilites() -> int:
    return services.relancer_disponibilites()


@shared_task
def traiter_confirmations() -> dict:
    from .confirmations import traiter_confirmations as traiter

    return traiter()


@shared_task
def alerter_poj() -> int:
    """Alerte les chefs de centre des créneaux sous le POJ dans le délai d'anticipation (spec 6.3)."""
    from kazern.organisation.models import CIS

    from .models import ObjectifPOJ
    from .previsions import alerter

    centres = CIS.objects.filter(pk__in=ObjectifPOJ.objects.filter(actif=True).values("cis_id"))
    return sum(alerter(cis) for cis in centres)
