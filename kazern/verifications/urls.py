from functools import wraps

from django.core.exceptions import PermissionDenied
from django.urls import path

from kazern.comptes.perimetre import acces_verifications

from . import views


def hors_pilotage(vue):
    """Le chef de centre et son adjoint pilotent : aucune vérification, même de garde (P6.1)."""

    @wraps(vue)
    def garde(request, *args, **kwargs):
        if request.user.is_authenticated and not acces_verifications(request.user):
            raise PermissionDenied("Le chef de centre ne fait ni ne conçoit de vérification.")
        return vue(request, *args, **kwargs)

    return garde


app_name = "verifications"
urlpatterns = [
    path("", hors_pilotage(views.a_faire), name="a_faire"),
    path("faire/", hors_pilotage(views.choisir_engin), name="choisir_engin"),
    path("saisie/<uuid:uid>/", hors_pilotage(views.saisie), name="saisie"),
    path("engin/<int:pk>/", hors_pilotage(views.engin_direct), name="engin"),
    path("engin/<int:pk>/apres-intervention/", hors_pilotage(views.apres_intervention), name="apres_intervention"),
    path("synchro/", hors_pilotage(views.synchro), name="synchro"),
    path("fiche/<uuid:uid>/", hors_pilotage(views.fiche), name="fiche"),
    path("photo/<int:pk>/", hors_pilotage(views.photo), name="photo"),
    path("suivi/", hors_pilotage(views.suivi), name="suivi"),
    path("conflits/", hors_pilotage(views.conflits), name="conflits"),
    path("conflits/<int:pk>/arbitrer/", hors_pilotage(views.arbitrer), name="arbitrer"),
    path("gabarits/", hors_pilotage(views.gabarits), name="gabarits"),
    path("gabarits/<int:pk>/", hors_pilotage(views.concepteur), name="concepteur"),
    path("gabarits/<int:pk>/action/", hors_pilotage(views.concepteur_action), name="concepteur_action"),
]
