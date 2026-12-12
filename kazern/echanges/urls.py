from django.urls import path

from . import views

app_name = "echanges"
urlpatterns = [
    path("", views.index, name="index"),
    path("modele/<slug:cle>/", views.modele, name="modele"),
    path("importer/<slug:cle>/", views.deposer, name="deposer"),
    path("import/<uuid:uid>/", views.apercu, name="apercu"),
    path("import/<uuid:uid>/confirmer/", views.confirmer, name="confirmer"),
    path("import/<uuid:uid>/abandonner/", views.abandonner, name="abandonner"),
    path("exporter/<slug:cle>/", views.exporter, name="exporter"),
]
