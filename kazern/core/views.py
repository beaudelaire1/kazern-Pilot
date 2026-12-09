from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from .context_processors import COOKIE_THEME, THEMES

# Indicateurs du tableau de bord du chef de centre (spec 13.1).
# Chacun deviendra réel avec son incrément ; d'ici là, l'état vide dit ce qui manque.
INDICATEURS = [
    ("Confirmations en attente", "coche", "Les confirmations de présence arrivent avec l'incrément 4."),
    ("Vérifications en retard", "liste", "Les fiches de vérification arrivent avec l'incrément 5."),
    ("Anomalies ouvertes", "alerte", "Le suivi des anomalies arrive avec l'incrément 5."),
    ("Rapports à rédiger", "registre", "Le registre des interventions arrive avec l'incrément 6."),
    ("Créneaux sous le POJ", "graphique", "Les prévisions d'effectifs arrivent avec l'incrément 7."),
    ("Échéances RH et formation", "horloge", "Les échéances arrivent avec l'incrément 2."),
]


@login_required
def accueil(request):
    return render(request, "core/accueil.html", {"indicateurs": INDICATEURS})


@require_POST
def changer_theme(request):
    theme = request.POST.get("theme", "auto")
    if theme not in THEMES:
        theme = "auto"
    if request.headers.get("HX-Request"):
        reponse = HttpResponse(status=204)
        reponse["HX-Trigger"] = f'{{"kp:theme": "{theme}"}}'
    else:
        suivant = request.POST.get("next", "/")
        if not url_has_allowed_host_and_scheme(suivant, {request.get_host()}, request.is_secure()):
            suivant = "/"
        reponse = HttpResponseRedirect(suivant)
    reponse.set_cookie(
        COOKIE_THEME, theme, max_age=60 * 60 * 24 * 365, samesite="Lax", secure=request.is_secure(), httponly=True
    )
    return reponse


@cache_control(no_cache=True)
def service_worker(request):
    """Servi à la racine pour couvrir tout le site (portée du service worker)."""
    contenu = render_to_string("pwa/sw.js", {"version": settings.KAZERN_VERSION})
    return HttpResponse(contenu, content_type="application/javascript")


@cache_control(max_age=3600)
def manifeste(request):
    return JsonResponse(
        {
            "name": settings.KAZERN_NOM_INSTANCE,
            "short_name": "Kazern",
            "lang": "fr",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#0F1623",
            "theme_color": "#0F1623",
            "icons": [
                {"src": static("img/icone.svg"), "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
                {
                    "src": static("img/icone-maskable.svg"),
                    "sizes": "any",
                    "type": "image/svg+xml",
                    "purpose": "maskable",
                },
            ],
        },
        content_type="application/manifest+json",
    )


def hors_ligne(request):
    return render(request, "core/hors_ligne.html")


def erreur_404(request, exception):
    return render(request, "erreurs/404.html", status=404)


def erreur_500(request):
    return render(request, "erreurs/500.html", {"id_requete": getattr(request, "id_requete", "")}, status=500)


def erreur_403(request, exception):
    return render(request, "erreurs/403.html", status=403)
