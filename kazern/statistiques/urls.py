from django.urls import path

from . import views

app_name = "statistiques"
urlpatterns = [
    path("", views.index, name="index"),
    path("<slug:cle>.xlsx", views.export, name="export"),
]
