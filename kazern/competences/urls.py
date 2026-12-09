from django.urls import path

from . import views

app_name = "competences"
urlpatterns = [
    path("", views.referentiel, name="referentiel"),
    path("conformite/", views.conformite, name="conformite"),
    path("eligibilite/", views.tester_eligibilite, name="eligibilite"),
]
