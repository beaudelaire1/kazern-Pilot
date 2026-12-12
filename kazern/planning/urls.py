from django.urls import path

from . import views, views_confirmations

app_name = "planning"
urlpatterns = [
    path("", views.calendrier, name="calendrier"),
    path("creer/", views.creer_planning, name="creer"),
    path("<int:pk>/generation/", views.generation, name="generation"),
    path("<int:pk>/publier/", views.publier, name="publier"),
    path("<int:pk>/pdf/", views.pdf_planning, name="pdf"),
    path("creneau/<int:pk>/", views.creneau, name="creneau"),
    path("creneau/<int:pk>/candidats/", views.candidats, name="candidats"),
    path("creneau/<int:pk>/affecter/", views.affecter, name="affecter"),
    path("affectation/<int:pk>/retirer/", views.retirer, name="retirer"),
    path("affectation/<int:pk>/indisponible/", views.indisponible, name="indisponible"),
    path("affectation/<int:pk>/echange/", views.demander_echange, name="demander_echange"),
    path("jour/", views.feuille_du_jour, name="jour"),
    path("mes-gardes/", views.mes_gardes, name="mes_gardes"),
    path("confirmation/<int:pk>/", views_confirmations.confirmation, name="confirmation"),
    path("agenda/", views.regenerer_ics, name="regenerer_ics"),
    path("agenda/<str:jeton>.ics", views.ics, name="ics"),
    path("disponibilites/", views.disponibilites, name="disponibilites"),
    path("disponibilites/centre/", views.disponibilites_centre, name="disponibilites_centre"),
    path("disponibilites/basculer/", views.basculer_disponibilite, name="basculer_disponibilite"),
    path("disponibilites/copier-semaine/", views.copier_semaine, name="copier_semaine"),
    path("disponibilites/plage/", views.ajouter_plage, name="ajouter_plage"),
    path("disponibilites/plage/<int:pk>/retirer/", views.supprimer_plage, name="supprimer_plage"),
    path("echanges/", views.echanges, name="echanges"),
    path("echanges/<int:pk>/repondre/", views.repondre_echange, name="repondre_echange"),
    path("echanges/<int:pk>/valider/", views.valider_echange, name="valider_echange"),
    path("compteurs/", views.compteurs, name="compteurs"),
    path("previsions/", views.previsions, name="previsions"),
    path("parametrage/", views.parametrage, name="parametrage"),
]
