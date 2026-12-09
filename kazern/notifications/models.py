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
    cis = models.ForeignKey(
        "organisation.CIS",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Imputation SMS",
    )
    prevu_le = models.DateTimeField(null=True, blank=True, help_text="Envoi différé (plage de silence, repli)")
    cree_le = models.DateTimeField(auto_now_add=True)
    envoye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cree_le"]

    def __str__(self):
        return f"{self.get_canal_display()} — {self.get_statut_display()}"


class Preferences(models.Model):
    """Préférences de l'agent : canaux et plage de silence (spec 14.1). Les critiques passent toujours."""

    utilisateur = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences_notification"
    )
    push = models.BooleanField("notifications push", default=True)
    sms = models.BooleanField("SMS", default=True)
    email = models.BooleanField("e-mail", default=True)
    silence_debut = models.TimeField("début de la plage de silence", null=True, blank=True)
    silence_fin = models.TimeField("fin de la plage de silence", null=True, blank=True)

    def __str__(self):
        return f"Préférences de {self.utilisateur}"

    def en_silence(self, heure) -> bool:
        if not self.silence_debut or not self.silence_fin:
            return False
        if self.silence_debut <= self.silence_fin:
            return self.silence_debut <= heure < self.silence_fin
        return heure >= self.silence_debut or heure < self.silence_fin


class AbonnementPush(models.Model):
    """Abonnement Web Push d'un navigateur (une ligne par appareil)."""

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="abonnements_push")
    endpoint = models.URLField(max_length=600, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=60)
    agent_utilisateur = models.CharField("navigateur", max_length=200, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.agent_utilisateur or self.endpoint[:60]


class ModeleMessage(models.Model):
    """Modèle de message éditable par SDIS (spec 14.1). Variables entre accolades : {agent}, {date}…"""

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="modeles_messages")
    code = models.SlugField(max_length=60)
    libelle = models.CharField(max_length=120)
    titre = models.CharField(max_length=150)
    corps = models.TextField()
    sms = models.CharField("version SMS", max_length=300, blank=True, help_text="160 caractères conseillés")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="modele_message_unique")]

    def __str__(self):
        return self.libelle
