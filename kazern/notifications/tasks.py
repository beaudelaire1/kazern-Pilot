"""Tâches d'envoi : exécution asynchrone et envois différés (silence, repli SMS)."""

from celery import shared_task

from . import services


@shared_task
def executer_envoi(envoi_id: int) -> str:
    return services.executer_envoi(envoi_id)


@shared_task
def traiter_envois_differes() -> int:
    return services.traiter_envois_differes()
