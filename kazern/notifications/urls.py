from django.urls import path

from . import views

app_name = "notifications"
urlpatterns = [
    path("", views.liste, name="liste"),
    path("<int:pk>/ouvrir/", views.ouvrir, name="ouvrir"),
    path("tout-lu/", views.tout_marquer_lu, name="tout_lu"),
    path("preferences/", views.preferences, name="preferences"),
    path("push/abonner/", views.abonner_push, name="abonner_push"),
    path("push/<int:pk>/retirer/", views.desabonner_push, name="desabonner_push"),
    path("tester/", views.tester, name="tester"),
]
