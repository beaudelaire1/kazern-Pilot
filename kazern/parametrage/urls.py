from django.urls import path

from . import views

app_name = "parametrage"
urlpatterns = [
    path("", views.index, name="index"),
    path("<slug:cle>/", views.liste, name="liste"),
    path("<slug:cle>/nouveau/", views.edition, name="nouveau"),
    path("<slug:cle>/<int:pk>/", views.edition, name="edition"),
    path("<slug:cle>/<int:pk>/archiver/", views.archiver, name="archiver"),
    path("<slug:cle>/<int:pk>/supprimer/", views.supprimer, name="supprimer"),
]
