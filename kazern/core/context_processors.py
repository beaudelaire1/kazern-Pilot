from django.conf import settings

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
    """L'entrée du menu à surligner : la vue exacte, sinon le module du même espace de noms."""
    vue = getattr(getattr(request, "resolver_match", None), "view_name", "") or ""
    for module in modules:
        if module.url == vue:
            return module.url
    espace = vue.split(":")[0] if ":" in vue else ""
    for module in modules:
        if espace and module.url and not module.exact and module.url.split(":")[0] == espace:
            return module.url
    return None


def interface(request):
    utilisateur = getattr(request, "user", None)
    connecte = utilisateur is not None and utilisateur.is_authenticated
    modules = modules_pour(utilisateur, hasattr(utilisateur, "agent")) if connecte else []
    return {
        "module_actif": module_actif(modules, request),
        "nom_instance": settings.KAZERN_NOM_INSTANCE,
        "version_kazern": settings.KAZERN_VERSION,
        "theme": theme_de(request),
        "themes_disponibles": THEMES_DISPONIBLES,
        "modules_navigation": modules,
        "notifications_non_lues": (
            request.user.notifications.filter(lue_le__isnull=True).count()
            if getattr(request, "user", None) is not None and request.user.is_authenticated
            else 0
        ),
    }
