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


def interface(request):
    utilisateur = getattr(request, "user", None)
    connecte = utilisateur is not None and utilisateur.is_authenticated
    return {
        "nom_instance": settings.KAZERN_NOM_INSTANCE,
        "version_kazern": settings.KAZERN_VERSION,
        "theme": theme_de(request),
        "themes_disponibles": THEMES_DISPONIBLES,
        "modules_navigation": modules_pour(utilisateur, hasattr(utilisateur, "agent")) if connecte else [],
        "notifications_non_lues": (
            request.user.notifications.filter(lue_le__isnull=True).count()
            if getattr(request, "user", None) is not None and request.user.is_authenticated
            else 0
        ),
    }
