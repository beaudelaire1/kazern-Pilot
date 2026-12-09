"""Tâches planifiées du parc (spec 9.1, 9.3)."""

from celery import shared_task

from . import services


@shared_task
def alerter_peremptions() -> int:
    return services.alerter_peremptions()


@shared_task
def alerter_echeances() -> int:
    return services.alerter_echeances()
