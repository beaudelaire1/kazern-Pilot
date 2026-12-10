from django.urls import path

from . import views

app_name = "rh"
urlpatterns = [
    path("", views.tableau_de_bord, name="tableau"),
    path("aptitude/", views.tableau_aptitude, name="aptitude"),
    path("visites/", views.liste_visites, name="visites"),
    path("visites/planifier/<uuid:uid>/", views.planifier_visite, name="planifier_visite"),
    path("visites/<uuid:uid>/", views.visite, name="visite"),
    path("visites/<uuid:uid>/<slug:action>/", views.action_visite, name="action_visite"),
    path("formations/", views.liste_formations, name="formations"),
    path("formations/calendrier/", views.calendrier_formations, name="calendrier_formations"),
    path("formations/<uuid:uid>/emargement/<int:seance>/", views.emargement, name="emargement"),
    path("formations/nouvelle/", views.edition_session, name="nouvelle_session"),
    path("formations/<uuid:uid>/", views.session, name="session"),
    path("formations/<uuid:uid>/modifier/", views.edition_session, name="modifier_session"),
    path("formations/<uuid:uid>/<slug:action>/", views.action_session, name="action_session"),
    path("habillement/", views.etat_habillement, name="habillement"),
    path("habillement/stock/", views.stock, name="stock"),
    path("habillement/demandes/", views.demandes, name="demandes"),
    path("habillement/demandes/<uuid:uid>/", views.demande, name="demande"),
    path("habillement/demandes/<uuid:uid>/avancer/", views.avancer_demande, name="avancer_demande"),
    path("habillement/demander/<uuid:uid>/", views.demande_pour, name="demande_pour"),
    path("tailles/<uuid:uid>/", views.tailles, name="tailles"),
    path("mes-tenues/", views.mes_tenues, name="mes_tenues"),
    path("dossiers/", views.liste_dossiers, name="dossiers"),
    path("dossiers/<uuid:uid>/", views.dossier_agent, name="dossier"),
    path("dossiers/<uuid:uid>/deposer/", views.deposer_piece, name="deposer_piece"),
    path("mon-dossier/", views.mon_dossier, name="mon_dossier"),
    path("rapports/", views.liste_rapports, name="rapports"),
    path("rapports/<slug:cle>.<str:format>", views.rapport, name="rapport"),
]
