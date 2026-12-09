from django.urls import path

from . import views_confirmations as vues

app_name = "confirmations"
urlpatterns = [
    path("", vues.suivi, name="suivi"),
    path("<int:pk>/relancer/", vues.relancer, name="relancer"),
]
