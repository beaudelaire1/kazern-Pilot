"""Tâches planifiées des vérifications (spec 10.2, 10.5)."""

from celery import shared_task

from . import services


@shared_task
def planifier() -> int:
    return services.planifier()


@shared_task
def relancer() -> int:
    return services.relancer()
