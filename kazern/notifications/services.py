"""Envoi des notifications. Les canaux push et SMS arrivent avec l'incrément 4 (spec 23.5)."""

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Canal, Envoi, Notification


def notifier(
    destinataires,
    titre: str,
    message: str,
    *,
    categorie: str,
    lien: str = "",
    critique: bool = False,
    cle_unicite: str = "",
    email: bool = True,
) -> list[Notification]:
    creees = []
    for utilisateur in destinataires:
        if utilisateur is None or not utilisateur.is_active:
            continue
        try:
            with transaction.atomic():
                notification = Notification.objects.create(
                    destinataire=utilisateur,
                    categorie=categorie,
                    titre=titre,
                    message=message,
                    lien=lien,
                    critique=critique,
                    cle_unicite=cle_unicite,
                )
        except IntegrityError:
            continue  # déjà notifié pour cette clé
        Envoi.objects.create(
            notification=notification, canal=Canal.IN_APP, statut=Envoi.Statut.ENVOYE, envoye_le=timezone.now()
        )
        if email and utilisateur.email:
            _envoyer_email(notification)
        creees.append(notification)
    return creees


def _envoyer_email(notification: Notification) -> None:
    envoi = Envoi.objects.create(notification=notification, canal=Canal.EMAIL)
    lien = f"\n\n{settings.KAZERN_URL_PUBLIQUE.rstrip('/')}{notification.lien}" if notification.lien else ""
    try:
        send_mail(
            f"[{settings.KAZERN_NOM_INSTANCE}] {notification.titre}",
            notification.message + lien,
            settings.DEFAULT_FROM_EMAIL,
            [notification.destinataire.email],
        )
    except Exception as erreur:  # noqa: BLE001 — l'échec est journalisé, jamais bloquant
        envoi.statut, envoi.detail = Envoi.Statut.ECHEC, str(erreur)[:250]
    else:
        envoi.statut, envoi.envoye_le = Envoi.Statut.ENVOYE, timezone.now()
    envoi.save(update_fields=["statut", "detail", "envoye_le"])


def marquer_lue(utilisateur, notification_id: int) -> None:
    Notification.objects.filter(pk=notification_id, destinataire=utilisateur, lue_le__isnull=True).update(
        lue_le=timezone.now()
    )
