from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from kazern.comptes.hors_ligne import ENTETE_CENTRE, ENTETE_COMPTE
from kazern.organisation.valeurs_par_defaut import defaut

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


COQUILLE_STATIQUE = (
    "css/kazern.css",
    "js/kazern.js",
    "js/hors-ligne.js",
    "js/session.js",
    "js/verification.js",
    "vendor/htmx.min.js",
    "fonts/inter-latin-wght-normal.woff2",
    "img/icone.svg",
)


def empreinte_coquille() -> str:
    """Empreinte du contenu des fichiers mis en cache par le service worker.

    Elle entre dans le nom du cache : dès qu'une feuille de style ou un script change, le navigateur
    installe un nouveau service worker et jette l'ancienne coquille. Sans elle, en développement
    (version « dev » fixe, URL sans empreinte), le navigateur gardait indéfiniment la première CSS.
    """
    import hashlib

    from django.contrib.staticfiles import finders

    somme = hashlib.sha256()
    for chemin in COQUILLE_STATIQUE:
        fichier = finders.find(chemin)
        if fichier:
            with open(fichier, "rb") as flux:
                somme.update(flux.read())
    return somme.hexdigest()[:12]


@cache_control(no_cache=True)
def service_worker(request):
    """Servi à la racine pour couvrir tout le site (portée du service worker)."""
    version = f"{settings.KAZERN_VERSION}-{empreinte_coquille()}"
    contenu = render_to_string(
        "pwa/sw.js",
        {
            "version": version,
            "coquille": COQUILLE_STATIQUE,
            "duree_heures": defaut("hors_ligne.duree_heures"),
            "entete_compte": ENTETE_COMPTE,
            "entete_centre": ENTETE_CENTRE,
        },
    )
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
    from kazern.core.vues import choisir_cis

    from . import kiosque as module

    cis, _ = choisir_cis(request)
    reponse = render(
        request,
        "core/kiosque.html",
        {"ecran": module.ecran(cis), "rafraichir": module.REFRESH_SECONDES},
    )
    reponse["Cache-Control"] = "no-store"
    return reponse
