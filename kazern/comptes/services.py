"""Services des comptes : verrouillage, double authentification, sessions, invitations."""

import hashlib

import segno
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.core import emails

from . import totp
from .models import AppareilTOTP, Invitation, SessionActive

# --- Verrouillage progressif (spec 1.2) -----------------------------------------------


def _cle(identifiant: str, adresse_ip: str) -> str:
    empreinte = hashlib.sha256(f"{identifiant.lower()}|{adresse_ip}".encode()).hexdigest()
    return f"kp:connexion:{empreinte}"


def est_verrouille(identifiant: str, adresse_ip: str) -> bool:
    return cache.get(_cle(identifiant, adresse_ip), 0) >= settings.KAZERN_CONNEXION_ESSAIS_MAX


def enregistrer_echec(identifiant: str, adresse_ip: str) -> int:
    cle = _cle(identifiant, adresse_ip)
    essais = cache.get(cle, 0) + 1
    # Verrou progressif : la durée double à chaque échec au-delà du seuil.
    depassement = max(0, essais - settings.KAZERN_CONNEXION_ESSAIS_MAX)
    duree = settings.KAZERN_CONNEXION_VERROU_SECONDES * (2 ** min(depassement, 6))
    cache.set(cle, essais, timeout=duree)
    return essais


def reinitialiser(identifiant: str, adresse_ip: str) -> None:
    cache.delete(_cle(identifiant, adresse_ip))


# --- Double authentification ----------------------------------------------------------


def preparer_totp(utilisateur) -> AppareilTOTP:
    # Le secret en attente reste le même d'un affichage à l'autre : un rechargement de la page
    # après le scan ne doit pas invalider ce que l'application vient d'enregistrer.
    # « Activer » (activer_totp) supprime l'appareil non confirmé pour repartir d'un secret neuf.
    appareil, _ = AppareilTOTP.objects.get_or_create(
        utilisateur=utilisateur, defaults={"secret": totp.nouveau_secret()}
    )
    return appareil


def uri_totp(appareil: AppareilTOTP) -> str:
    return totp.uri_provisionnement(appareil.secret, appareil.utilisateur.username, settings.KAZERN_NOM_INSTANCE)


def qr_svg(appareil: AppareilTOTP) -> str:
    uri = uri_totp(appareil)
    # omitsize : viewBox au lieu de width/height fixes, pour que le CSS redimensionne le QR
    # au lieu de le rogner. border=4 : zone de silence minimale exigée par la norme QR.
    return segno.make(uri, error="m").svg_inline(scale=1, dark="#000000", light="#FFFFFF", border=4, omitsize=True)


def verifier_totp(appareil: AppareilTOTP, code: str) -> bool:
    with transaction.atomic():
        appareil = AppareilTOTP.objects.select_for_update().get(pk=appareil.pk)
        pas = totp.verifier(appareil.secret, code, appareil.dernier_pas)
        if pas is None:
            return False
        appareil.dernier_pas = pas
        champs = ["dernier_pas"]
        if not appareil.est_actif:
            appareil.confirme_le = timezone.now()
            champs.append("confirme_le")
        appareil.save(update_fields=champs)
    return True


# --- Sessions ---------------------------------------------------------------------------


def revoquer_session(utilisateur, session_active_id: int) -> bool:
    session = SessionActive.objects.filter(pk=session_active_id, utilisateur=utilisateur).first()
    if session is None:
        return False
    Session.objects.filter(session_key=session.cle_session).delete()
    session.delete()
    return True


def revoquer_toutes_les_sessions(utilisateur) -> int:
    cles = list(SessionActive.objects.filter(utilisateur=utilisateur).values_list("cle_session", flat=True))
    Session.objects.filter(session_key__in=cles).delete()
    return SessionActive.objects.filter(utilisateur=utilisateur).delete()[0]


# --- Invitations --------------------------------------------------------------------------


def inviter(utilisateur, cree_par=None) -> str:
    """Envoie une invitation à usage unique ; renvoie le lien (utile en test et en secours)."""
    if not utilisateur.email:
        raise ValueError("Une adresse e-mail est nécessaire pour inviter cet utilisateur.")
    Invitation.objects.filter(utilisateur=utilisateur, utilisee_le__isnull=True).update(expire_le=timezone.now())
    invitation, jeton = Invitation.creer(utilisateur, cree_par)
    lien = settings.KAZERN_URL_PUBLIQUE.rstrip("/") + reverse("comptes:invitation", args=[jeton])
    emails.envoyer(
        "invitation", [utilisateur.email], {"utilisateur": utilisateur, "lien": lien, "expire_le": invitation.expire_le}
    )
    journaliser(EvenementAudit.Action.CREATION, acteur=cree_par, objet=invitation)
    return lien


@transaction.atomic
def accepter_invitation(invitation: Invitation, mot_de_passe: str):
    invitation = Invitation.objects.select_for_update().get(pk=invitation.pk)
    if invitation.utilisee_le is not None or invitation.expire_le <= timezone.now():
        raise ValueError("Invitation déjà utilisée ou expirée.")
    utilisateur = invitation.utilisateur
    utilisateur.set_password(mot_de_passe)
    utilisateur.is_active = True
    utilisateur.save()
    invitation.utilisee_le = timezone.now()
    invitation.save(update_fields=["utilisee_le"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=utilisateur, objet=utilisateur, apres={"activation": True})
    return utilisateur
