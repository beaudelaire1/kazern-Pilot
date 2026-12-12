from django.urls import path

from . import views, views_arborescence

app_name = "materiel"
urlpatterns = [
    path("", views.parc, name="parc"),
    path("engin/<int:pk>/", views.engin, name="engin"),
    path("engin/<int:pk>/disponibilite/", views.disponibilite, name="disponibilite"),
    path("engin/<int:pk>/ecarter-proposition/", views.ecarter_proposition, name="ecarter_proposition"),
    path("stocks/", views.stocks, name="stocks"),
    path("stocks/mouvement/", views.mouvement, name="mouvement"),
    path("peremptions/", views.peremptions, name="peremptions"),
    path("suivi/", views.serialises, name="serialises"),
    path("anomalies/", views.anomalies, name="anomalies"),
    path("anomalies/nouvelle/", views.nouvelle_anomalie, name="nouvelle_anomalie"),
    path("anomalies/<int:pk>/", views.anomalie, name="anomalie"),
    path("arborescence/<str:genre>/<int:pk>/", views_arborescence.arborescence, name="arborescence"),
    path("arborescence/<str:genre>/<int:pk>/action/", views_arborescence.action, name="arborescence_action"),
    path("armement/charger-fiches/", views.charger_fiches_armement, name="charger_fiches_armement"),
    path("armement/<int:pk>/appliquer/", views_arborescence.appliquer, name="armement_appliquer"),
    path("photo/<int:pk>/", views_arborescence.photo, name="photo"),
]
