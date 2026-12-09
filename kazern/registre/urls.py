from django.urls import path

from . import views

app_name = "registre"
urlpatterns = [
    path("", views.registre, name="registre"),
    path("saisie/", views.saisie, name="saisie"),
    path("saisie/engagement/", views.engagement, name="engagement"),
    path("intervention/<int:pk>/", views.intervention, name="intervention"),
    path("rapports/", views.a_valider, name="a_valider"),
    path("rapport/<int:pk>/", views.rapport, name="rapport"),
    path("rapport/<int:pk>/pdf/", views.rapport_pdf, name="rapport_pdf"),
    path("rapport/<int:pk>/<str:action>/", views.decision, name="decision"),
    path("main-courante/", views.main_courante, name="main_courante"),
    path("passation/", views.passation, name="passation"),
    path("passation/<int:pk>/reception/", views.accuser_reception, name="accuser_reception"),
    path("statistiques/", views.statistiques, name="statistiques"),
]
