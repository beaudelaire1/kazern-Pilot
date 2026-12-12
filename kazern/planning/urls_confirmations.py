from django.urls import path

from . import views_confirmations as vues

app_name = "confirmations"
urlpatterns = [
    path("", vues.suivi, name="suivi"),
    path("<int:pk>/relancer/", vues.relancer, name="relancer"),
    path("demander/<int:pk>/", vues.demander, name="demander"),
    path("demander/garde/<int:pk>/", vues.demander_garde, name="demander_garde"),
]
