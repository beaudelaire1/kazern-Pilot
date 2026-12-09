from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from kazern.core import views as core_views
from kazern.planning.views_confirmations import confirmer_lien

admin.site.site_header = "Kazern Pilot — administration"
admin.site.site_title = "Kazern Pilot"

urlpatterns = [
    path("", include("kazern.core.urls")),
    path("comptes/", include("kazern.comptes.urls")),
    path("notifications/", include("kazern.notifications.urls")),
    path("personnel/", include("kazern.personnel.urls")),
    path("competences/", include("kazern.competences.urls")),
    path("planning/", include("kazern.planning.urls")),
    path("materiel/", include("kazern.materiel.urls")),
    path("verifications/", include("kazern.verifications.urls")),
    path("registre/", include("kazern.registre.urls")),
    path("parametrage/", include("kazern.parametrage.urls")),
    path("echanges/", include("kazern.echanges.urls")),
    path("documents/", include("kazern.documents.urls")),
    path("rh/", include("kazern.rh.urls")),
    path("statistiques/", include("kazern.statistiques.urls")),
    path("confirmations/", include("kazern.planning.urls_confirmations")),
    path("c/<str:jeton>/", confirmer_lien, name="confirmer_lien"),
    path("sw.js", core_views.service_worker, name="service_worker"),
    path("manifest.webmanifest", core_views.manifeste, name="manifeste"),
    path(settings.ADMIN_URL, admin.site.urls),
]

handler403 = "kazern.core.views.erreur_403"
handler404 = "kazern.core.views.erreur_404"
handler500 = "kazern.core.views.erreur_500"
