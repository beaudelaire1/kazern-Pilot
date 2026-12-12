from django.urls import path

from . import qui_est_qui, views

app_name = "personnel"
urlpatterns = [
    path("", views.annuaire, name="annuaire"),
    path("nouveau/", views.nouvel_agent, name="nouveau"),
    path("echeances/", views.tableau_echeances, name="echeances"),
    path("mes-donnees/", views.mes_donnees, name="mes_donnees"),
    path("mes-competences/", views.mes_competences, name="mes_competences"),
    path("mes-obligations/", views.mes_obligations, name="mes_obligations"),
    path("par-grade/", views.par_grade, name="par_grade"),
    path("qui-est-qui/", qui_est_qui.qui_est_qui, name="qui_est_qui"),
    path("<uuid:uid>/photo/", views.photo, name="photo"),
    path("<uuid:uid>/photo/changer/", views.changer_photo, name="changer_photo"),
    path("demandes/", views.demandes_rectification, name="demandes"),
    path("<uuid:uid>/", views.fiche, name="fiche"),
    path("<uuid:uid>/fiche.pdf", views.fiche_pdf, name="fiche_pdf"),
    path("<uuid:uid>/modifier/", views.modifier_agent, name="modifier"),
    path("<uuid:uid>/aptitude/", views.saisir_aptitude, name="aptitude"),
    path("<uuid:uid>/documents/deposer/", views.deposer_document, name="deposer_document"),
    path("<uuid:uid>/documents/<int:pk>/", views.telecharger_document, name="document"),
    path("<uuid:uid>/inviter/", views.inviter_agent, name="inviter"),
    path("<uuid:uid>/ajouter/<slug:nature>/", views.ajouter, name="ajouter"),
    path("<uuid:uid>/<slug:nature>/<int:pk>/<slug:action>/", views.corriger, name="corriger"),
]
