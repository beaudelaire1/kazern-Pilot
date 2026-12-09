from django.urls import path

from . import views

app_name = "personnel"
urlpatterns = [
    path("", views.annuaire, name="annuaire"),
    path("nouveau/", views.nouvel_agent, name="nouveau"),
    path("echeances/", views.tableau_echeances, name="echeances"),
    path("mes-donnees/", views.mes_donnees, name="mes_donnees"),
    path("demandes/", views.demandes_rectification, name="demandes"),
    path("<uuid:uid>/", views.fiche, name="fiche"),
    path("<uuid:uid>/modifier/", views.modifier_agent, name="modifier"),
    path("<uuid:uid>/aptitude/", views.saisir_aptitude, name="aptitude"),
    path("<uuid:uid>/documents/deposer/", views.deposer_document, name="deposer_document"),
    path("<uuid:uid>/documents/<int:pk>/", views.telecharger_document, name="document"),
    path("<uuid:uid>/inviter/", views.inviter_agent, name="inviter"),
    path("<uuid:uid>/ajouter/<slug:nature>/", views.ajouter, name="ajouter"),
]
