"""Moteur de notifications (spec 14) : in-app, e-mail, push web, SMS — journal d'envoi et de lecture."""

from django.conf import settings
from django.db import models


class Canal(models.TextChoices):
    IN_APP = "in_app", "Dans l'application"
    EMAIL = "email", "E-mail"
    PUSH = "push", "Notification push"
    SMS = "sms", "SMS"


class Notification(models.Model):
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    categorie = models.CharField(max_length=40)
    titre = models.CharField(max_length=150)
    message = models.TextField()
    lien = models.CharField(max_length=300, blank=True)
    critique = models.BooleanField(default=False)
    cle_unicite = models.CharField(
        max_length=150, blank=True, help_text="Évite les doublons (ex. une alerte d'échéance par palier)"
    )
    cree_le = models.DateTimeField(auto_now_add=True)
    lue_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        constraints = [
            models.UniqueConstraint(
                fields=["destinataire", "cle_unicite"],
                name="notification_unique",
                condition=~models.Q(cle_unicite=""),
            )
        ]

    def __str__(self):
        return self.titre


class Envoi(models.Model):
    """Journal d'envoi par canal (spec 14.1)."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        ENVOYE = "envoye", "Envoyé"
        ECHEC = "echec", "Échec"
        IGNORE = "ignore", "Ignoré"

    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="envois")
    canal = models.CharField(max_length=10, choices=Canal.choices)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    detail = models.CharField(max_length=255, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    envoye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cree_le"]

    def __str__(self):
        return f"{self.get_canal_display()} — {self.get_statut_display()}"
