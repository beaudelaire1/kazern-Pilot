"""Journal d'audit en ajout seul (spec 1.3)."""

from django.conf import settings
from django.db import models


class JournalImmuable(Exception):
    pass


class EvenementAudit(models.Model):
    class Action(models.TextChoices):
        CONSULTATION = "consultation", "Consultation sensible"
        CREATION = "creation", "Création"
        MODIFICATION = "modification", "Modification"
        SUPPRESSION = "suppression", "Suppression"
        EXPORT = "export", "Export"
        CONNEXION = "connexion", "Connexion"
        REFUS = "refus", "Accès refusé"

    horodatage = models.DateTimeField(auto_now_add=True, db_index=True)
    acteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    objet_type = models.CharField(max_length=100, blank=True)
    objet_id = models.CharField(max_length=64, blank=True)
    avant = models.JSONField(null=True, blank=True)
    apres = models.JSONField(null=True, blank=True)
    id_requete = models.CharField(max_length=64, blank=True)

    class Meta:
        verbose_name = "événement d'audit"
        verbose_name_plural = "journal d'audit"
        ordering = ["-horodatage"]
        default_permissions = ("view",)

    def __str__(self):
        return f"{self.horodatage:%d/%m/%Y %H:%M} {self.get_action_display()} {self.objet_type}#{self.objet_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise JournalImmuable("Le journal d'audit est en ajout seul : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise JournalImmuable("Le journal d'audit est en ajout seul : suppression interdite.")
