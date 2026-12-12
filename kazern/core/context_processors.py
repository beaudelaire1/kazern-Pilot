from functools import lru_cache

from django.conf import settings
from django.urls import NoReverseMatch, reverse

from kazern.comptes.hors_ligne import compte_de
from kazern.comptes.perimetre import acces_verifications, pilote_le_centre

from .navigation import modules_pour

THEMES = ("auto", "clair", "sombre")
COOKIE_THEME = "kp_theme"
THEMES_DISPONIBLES = (
    ("clair", "Thème clair", "soleil"),
    ("auto", "Thème de l'appareil", "auto"),
    ("sombre", "Thème sombre", "lune"),
)


def theme_de(request) -> str:
    theme = request.COOKIES.get(COOKIE_THEME, "auto")
    return theme if theme in THEMES else "auto"


def module_actif(modules, request) -> str | None:
    """L'entrée du menu à surligner, y compris dans les sous-pages d'un module.

    Ordre : la vue exacte, puis une vue ou un espace de noms rattaché (`couvre`), puis le préfixe
    d'URL le plus long (la fiche « /personnel/<uid>/ » relève de « /personnel/ »), enfin l'espace de noms.
    """
    correspondance = getattr(request, "resolver_match", None)
    vue = getattr(correspondance, "view_name", "") or ""
    espace = vue.split(":")[0] if ":" in vue else ""
    for module in modules:
        if module.url == vue:
            return module.url
    for module in modules:
        if module.url and (vue in module.couvre or (espace and espace in module.couvre)):
            return module.url
    chemin = getattr(request, "path", "") or ""
    meilleur, longueur = None, 1  # la racine « / » (tableau de bord) ne couvre que sa propre page
    for module in modules:
        if not module.url or module.exact:
            continue
        prefixe = _chemin_du_module(module.url)
        if prefixe and len(prefixe) > longueur and chemin.startswith(prefixe):
            meilleur, longueur = module.url, len(prefixe)
    if meilleur:
        return meilleur
    for module in modules:
        if espace and module.url and not module.exact and module.url.split(":")[0] == espace:
            return module.url
    return None


@lru_cache(maxsize=128)
def _chemin_du_module(nom_url: str) -> str:
    try:
        return reverse(nom_url)
    except NoReverseMatch:
        return ""


def interface(request):
    utilisateur = getattr(request, "user", None)
    connecte = utilisateur is not None and utilisateur.is_authenticated
    modules = modules_pour(utilisateur, hasattr(utilisateur, "agent")) if connecte else []
    return {
        # Le chef de centre et son adjoint pilotent : ni vérification ni geste de terrain (P6.1).
        "pilote_centre": connecte and pilote_le_centre(utilisateur),
        "acces_verifications": connecte and acces_verifications(utilisateur),
        "module_actif": module_actif(modules, request),
        "nom_instance": settings.KAZERN_NOM_INSTANCE,
        "version_kazern": settings.KAZERN_VERSION,
        "inactivite_secondes": settings.KAZERN_INACTIVITE_MINUTES * 60,
        "compte_hors_ligne": compte_de(utilisateur),
        "theme": theme_de(request),
        "themes_disponibles": THEMES_DISPONIBLES,
        "modules_navigation": modules,
        "notifications_non_lues": (
            request.user.notifications.filter(lue_le__isnull=True).count()
            if getattr(request, "user", None) is not None and request.user.is_authenticated
            else 0
        ),
    }
