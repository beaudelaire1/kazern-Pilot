from django.urls import path

from . import views

app_name = "verifications"
urlpatterns = [
    path("", views.a_faire, name="a_faire"),
    path("faire/", views.choisir_engin, name="choisir_engin"),
    path("saisie/<uuid:uid>/", views.saisie, name="saisie"),
    path("engin/<int:pk>/", views.engin_direct, name="engin"),
    path("engin/<int:pk>/apres-intervention/", views.apres_intervention, name="apres_intervention"),
    path("synchro/", views.synchro, name="synchro"),
    path("fiche/<uuid:uid>/", views.fiche, name="fiche"),
    path("photo/<int:pk>/", views.photo, name="photo"),
    path("suivi/", views.suivi, name="suivi"),
    path("conflits/", views.conflits, name="conflits"),
    path("conflits/<int:pk>/arbitrer/", views.arbitrer, name="arbitrer"),
    path("gabarits/", views.gabarits, name="gabarits"),
    path("gabarits/<int:pk>/", views.concepteur, name="concepteur"),
    path("gabarits/<int:pk>/action/", views.concepteur_action, name="concepteur_action"),
]
