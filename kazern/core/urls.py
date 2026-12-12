from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("theme/", views.changer_theme, name="theme"),
    path("hors-ligne/", views.hors_ligne, name="hors_ligne"),
    path("kiosque/", views.kiosque, name="kiosque"),
]
