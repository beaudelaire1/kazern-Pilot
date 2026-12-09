from celery import shared_task

from . import services


@shared_task
def relancer_rapports():
    return services.relancer_rapports()
