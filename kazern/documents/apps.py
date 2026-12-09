from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "kazern.documents"
    label = "documents_cis"
    verbose_name = "Documents du centre"
