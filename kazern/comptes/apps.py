from django.apps import AppConfig


class ComptesConfig(AppConfig):
    name = "kazern.comptes"
    label = "comptes"
    verbose_name = "Comptes et authentification"

    def ready(self):
        from . import signals  # noqa: F401
