"""Imports Excel : le fichier déposé est conservé le temps de l'aperçu, puis le bilan reste."""

import uuid

from django.conf import settings
from django.db import models


class ImportExcel(models.Model):
    class Etat(models.TextChoices):
        ANALYSE = "analyse", "Analysé, en attente de confirmation"
        APPLIQUE = "applique", "Appliqué"
        ABANDONNE = "abandonne", "Abandonné"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="+")
    nature = models.CharField(max_length=30)
    nom_fichier = models.CharField(max_length=200)
    # Contenu du classeur jusqu'à la confirmation ; vidé une fois l'import appliqué ou abandonné.
    contenu = models.BinaryField(null=True, blank=True)
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.ANALYSE)
    bilan = models.JSONField(default=dict, blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    applique_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "import Excel"
        verbose_name_plural = "imports Excel"

    def __str__(self):
        return f"Import {self.nature} du {self.cree_le:%d/%m/%Y %H:%M}"
