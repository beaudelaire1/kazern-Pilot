from django.urls import path

from . import inactivite, views

app_name = "comptes"

urlpatterns = [
    path("connexion/", views.Connexion.as_view(), name="connexion"),
    path("deconnexion/", views.Deconnexion.as_view(), name="deconnexion"),
    path("session/prolonger/", inactivite.prolonger, name="prolonger"),
    path("double-authentification/", views.double_authentification, name="double_authentification"),
    path("double-authentification/activer/", views.activer_totp, name="activer_totp"),
    path("securite/", views.securite, name="securite"),
    path("mot-de-passe/", views.changer_mot_de_passe, name="changer_mot_de_passe"),
    path("securite/sessions/<int:pk>/revoquer/", views.revoquer_session, name="revoquer_session"),
    path("invitation/<str:jeton>/", views.invitation, name="invitation"),
]
