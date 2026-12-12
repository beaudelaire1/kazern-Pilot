from django.urls import path

from . import views

app_name = "documents"
urlpatterns = [
    path("", views.index, name="index"),
    path("nouveau/", views.nouveau, name="nouveau"),
    path("charte/", views.charte, name="charte"),
    path("charte/apercu/", views.charte_apercu, name="charte_apercu"),
    path("modeles/", views.modeles, name="modeles"),
    path("modeles/nouveau/", views.modele_edition, name="modele_nouveau"),
    path("modeles/<uuid:uid>/", views.modele_edition, name="modele"),
    path("modeles/<uuid:uid>/archiver/", views.modele_basculer, name="modele_basculer"),
    path("modeles/<uuid:uid>/supprimer/", views.modele_supprimer, name="modele_supprimer"),
    path("<uuid:uid>/", views.document, name="document"),
    path("<uuid:uid>/modifier/", views.modifier, name="modifier"),
    path("<uuid:uid>/apercu/", views.apercu, name="apercu"),
    path("<uuid:uid>/pdf/", views.pdf, name="pdf"),
    path("<uuid:uid>/soumettre/", views.soumettre, name="soumettre"),
    path("<uuid:uid>/retirer/", views.retirer, name="retirer"),
    path("<uuid:uid>/renvoyer/", views.renvoyer, name="renvoyer"),
    path("<uuid:uid>/valider/", views.valider, name="valider"),
    path("<uuid:uid>/classer/", views.classer, name="classer"),
    path("<uuid:uid>/versions/<int:numero>/", views.version, name="version"),
    path("<uuid:uid>/pieces/", views.joindre, name="joindre"),
    path("<uuid:uid>/pieces/<uuid:piece_uid>/", views.piece, name="piece"),
    path("<uuid:uid>/pieces/<uuid:piece_uid>/retirer/", views.piece_retirer, name="piece_retirer"),
    path("<uuid:uid>/diffuser/", views.diffuser, name="diffuser"),
    path("<uuid:uid>/lu/", views.lu, name="lu"),
    path("<uuid:uid>/relancer/", views.relancer, name="relancer"),
    path("<uuid:uid>/archiver/", views.archiver, name="archiver"),
    path("<uuid:uid>/supprimer/", views.supprimer, name="supprimer"),
]
