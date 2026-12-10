from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from . import tableau_de_bord
from .context_processors import COOKIE_THEME, THEMES


@login_required
def accueil(request):
    return render(request, "core/accueil.html", {"tableau": tableau_de_bord.construire(request)})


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


@login_required
def kiosque(request):
    """Écran de remise affiché au centre : lecture seule, rafraîchi toutes les minutes (spec 7.5)."""
    from kazern.comptes.perimetre import cis_accessibles
    from kazern.core.vues import refuser
    from kazern.organisation.models import CIS

    from . import kiosque as module

    ids = set(cis_accessibles(request.user))
    agent = getattr(request.user, "agent", None)
    if agent is not None:
        ids |= set(agent.affectations.values_list("cis_id", flat=True))
    centres = list(CIS.objects.filter(pk__in=ids).order_by("nom"))
    if not centres:
        refuser(request, "aucun centre dans le périmètre")
    voulu = request.GET.get("cis")
    cis = next((c for c in centres if str(c.pk) == voulu), centres[0])
    reponse = render(
        request,
        "core/kiosque.html",
        {"ecran": module.ecran(cis), "rafraichir": module.REFRESH_SECONDES},
    )
    reponse["Cache-Control"] = "no-store"
    return reponse
