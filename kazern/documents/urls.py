from django.urls import path

from . import views

app_name = "documents"
urlpatterns = [
    path("", views.index, name="index"),
    path("nouveau/", views.nouveau, name="nouveau"),
    path("charte/", views.charte, name="charte"),
    path("charte/apercu/", views.charte_apercu, name="charte_apercu"),
    path("<uuid:uid>/", views.document, name="document"),
    path("<uuid:uid>/modifier/", views.modifier, name="modifier"),
    path("<uuid:uid>/apercu/", views.apercu, name="apercu"),
    path("<uuid:uid>/pdf/", views.pdf, name="pdf"),
    path("<uuid:uid>/diffuser/", views.diffuser, name="diffuser"),
    path("<uuid:uid>/lu/", views.lu, name="lu"),
    path("<uuid:uid>/relancer/", views.relancer, name="relancer"),
    path("<uuid:uid>/archiver/", views.archiver, name="archiver"),
    path("<uuid:uid>/supprimer/", views.supprimer, name="supprimer"),
]
