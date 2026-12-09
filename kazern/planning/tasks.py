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
