"""Moteur unique de notifications (spec 14) : in-app, e-mail, push web, SMS.

Règles :
- l'in-app est toujours créée ; e-mail, push et SMS suivent les préférences de l'agent ;
- plage de silence : push et SMS non critiques sont différés à la fin de la plage ;
- repli : un SMS demandé part si la notification push n'est pas lue après un délai paramétrable ;
- plafond SMS mensuel par CIS : au-delà, les SMS non critiques sont suspendus et le chef de centre alerté ;
- tout envoi est journalisé (Envoi), aucun échec n'est bloquant.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from kazern.organisation.valeurs_par_defaut import defaut

from .canaux import ErreurEnvoi, envoyer_push, fournisseur_sms, normaliser_numero
from .models import AbonnementPush, Canal, Envoi, ModeleMessage, Notification, Preferences

journal = logging.getLogger("kazern.notifications")

REPLI_SMS_MINUTES = 15
PLAFOND_SMS_DEFAUT = defaut("sms.plafond_mensuel")


def preferences(utilisateur) -> Preferences:
    return Preferences.objects.filter(utilisateur=utilisateur).first() or Preferences(utilisateur=utilisateur)


def _fin_de_silence(prefs: Preferences, maintenant: datetime) -> datetime:
    local = timezone.localtime(maintenant)
    fin = local.replace(hour=prefs.silence_fin.hour, minute=prefs.silence_fin.minute, second=0, microsecond=0)
    if fin <= local:
        fin += timedelta(days=1)
    return fin


def numero_sms(utilisateur) -> str:
    agent = getattr(utilisateur, "agent", None)
    return normaliser_numero(agent.telephone) if agent is not None and agent.telephone else ""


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
    push: bool = True,
    sms: str = "",
    cis=None,
) -> list[Notification]:
    """Notifie chaque destinataire. `sms` : texte court à envoyer par SMS (repli ou direct)."""
    creees = []
    maintenant = timezone.now()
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
            notification=notification, canal=Canal.IN_APP, statut=Envoi.Statut.ENVOYE, envoye_le=maintenant
        )
        prefs = preferences(utilisateur)
        silence = not critique and prefs.en_silence(timezone.localtime(maintenant).time())
        quand = _fin_de_silence(prefs, maintenant) if silence else maintenant
        if email and prefs.email and utilisateur.email:
            _envoyer_email(notification)
        a_lancer = []
        push_prevu = push and prefs.push and AbonnementPush.objects.filter(utilisateur=utilisateur).exists()
        if push_prevu:
            envoi = Envoi.objects.create(notification=notification, canal=Canal.PUSH, cis=cis, prevu_le=quand)
            a_lancer.append(envoi.pk)
        if sms and (prefs.sms or critique) and numero_sms(utilisateur):
            delai = timedelta(minutes=REPLI_SMS_MINUTES) if push_prevu else timedelta(0)
            envoi = Envoi.objects.create(
                notification=notification, canal=Canal.SMS, cis=cis, prevu_le=quand + delai, detail=sms[:255]
            )
            if not push_prevu:
                a_lancer.append(envoi.pk)
        if not silence:
            for pk in a_lancer:
                transaction.on_commit(lambda pk=pk: _differer(pk))
        creees.append(notification)
    return creees


def notifier_modele(code: str, sdis, destinataires, contexte: dict, **options) -> list[Notification]:
    """Notification à partir d'un modèle éditable (spec 14.1), sinon des textes par défaut fournis."""
    modele = ModeleMessage.objects.filter(sdis=sdis, code=code).first()
    titre, corps, sms = options.pop("titre"), options.pop("message"), options.pop("sms", "")
    if modele:
        titre, corps, sms = modele.titre, modele.corps, modele.sms or sms
    try:
        titre, corps, sms = (t.format(**contexte) for t in (titre, corps, sms))
    except (KeyError, IndexError, ValueError):
        journal.warning("Modèle %s : variable inconnue, textes laissés tels quels", code)
    return notifier(destinataires, titre, corps, sms=sms, **options)


def _differer(envoi_id: int) -> None:
    from .tasks import executer_envoi

    executer_envoi.delay(envoi_id)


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


# --- Exécution des envois push et SMS ----------------------------------------------------------


def _terminer(envoi: Envoi, statut, detail="") -> None:
    envoi.statut = statut
    envoi.detail = detail[:255] if detail else envoi.detail
    envoi.envoye_le = timezone.now() if statut == Envoi.Statut.ENVOYE else None
    envoi.save(update_fields=["statut", "detail", "envoye_le"])


def plafond_sms_atteint(cis) -> bool:
    if cis is None:
        return False
    from kazern.organisation.selectors import valeur_parametre

    plafond = int(valeur_parametre("sms.plafond_mensuel", cis, timezone.localdate(), defaut=PLAFOND_SMS_DEFAUT))
    debut = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (
        Envoi.objects.filter(canal=Canal.SMS, cis=cis, statut=Envoi.Statut.ENVOYE, envoye_le__gte=debut).count()
        >= plafond
    )


def _alerter_plafond(cis) -> None:
    from kazern.comptes.models import Habilitation, Role

    chefs = [
        h.utilisateur for h in Habilitation.objects.filter(role=Role.CHEF_CENTRE, cis=cis).select_related("utilisateur")
    ]
    notifier(
        chefs,
        "Plafond SMS atteint",
        f"Le plafond mensuel de SMS de {cis.nom} est atteint : les SMS non critiques sont suspendus jusqu'au mois prochain.",
        categorie="notifications",
        critique=True,
        cle_unicite=f"plafond-sms:{cis.pk}:{timezone.localdate():%Y-%m}",
        sms="",
    )


def executer_envoi(envoi_id: int) -> str:
    envoi = Envoi.objects.select_related("notification__destinataire", "cis").filter(pk=envoi_id).first()
    if envoi is None or envoi.statut != Envoi.Statut.EN_ATTENTE:
        return "deja_traite"
    notification = envoi.notification
    if envoi.canal == Canal.PUSH:
        abonnements = list(AbonnementPush.objects.filter(utilisateur=notification.destinataire))
        donnees = {
            "titre": notification.titre,
            "message": notification.message,
            "lien": notification.lien,
            "id": notification.pk,
            "critique": notification.critique,
        }
        reussis, erreurs = 0, []
        for abonnement in abonnements:
            try:
                envoyer_push(abonnement, donnees, urgent=notification.critique)
                reussis += 1
            except ErreurEnvoi as erreur:
                erreurs.append(str(erreur))
                if erreur.definitif:
                    abonnement.delete()
        _terminer(envoi, Envoi.Statut.ENVOYE if reussis else Envoi.Statut.ECHEC, "; ".join(erreurs))
        if not reussis:
            # Échec push → le SMS prévu en repli part tout de suite (spec 21.12).
            Envoi.objects.filter(notification=notification, canal=Canal.SMS, statut=Envoi.Statut.EN_ATTENTE).update(
                prevu_le=timezone.now()
            )
        return envoi.statut
    if envoi.canal == Canal.SMS:
        if notification.lue_le is not None:
            _terminer(envoi, Envoi.Statut.IGNORE, "lue avant le repli SMS")
            return envoi.statut
        if not notification.critique and plafond_sms_atteint(envoi.cis):
            _terminer(envoi, Envoi.Statut.IGNORE, "plafond SMS du centre atteint")
            _alerter_plafond(envoi.cis)
            return envoi.statut
        numero = numero_sms(notification.destinataire)
        if not numero:
            _terminer(envoi, Envoi.Statut.IGNORE, "aucun numéro")
            return envoi.statut
        try:
            fournisseur_sms().envoyer(numero, envoi.detail or notification.titre)
        except Exception as erreur:  # noqa: BLE001
            _terminer(envoi, Envoi.Statut.ECHEC, str(erreur))
            if notification.destinataire.email and not notification.envois.filter(canal=Canal.EMAIL).exists():
                _envoyer_email(notification)  # échec SMS → e-mail (spec 21.12)
        else:
            _terminer(envoi, Envoi.Statut.ENVOYE)
        return envoi.statut
    return "canal_inconnu"


def traiter_envois_differes(maintenant=None) -> int:
    maintenant = maintenant or timezone.now()
    ids = list(
        Envoi.objects.filter(statut=Envoi.Statut.EN_ATTENTE, prevu_le__lte=maintenant)
        .exclude(canal__in=[Canal.EMAIL, Canal.IN_APP])
        .order_by("prevu_le")
        .values_list("pk", flat=True)[:500]
    )
    for pk in ids:
        executer_envoi(pk)
    return len(ids)


def marquer_lue(utilisateur, notification_id: int) -> None:
    Notification.objects.filter(pk=notification_id, destinataire=utilisateur, lue_le__isnull=True).update(
        lue_le=timezone.now()
    )
