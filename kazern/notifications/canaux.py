"""Adaptateurs d'envoi (spec 21.2 : connecteurs externes derrière une interface remplaçable).

- SMS : le fournisseur (français, couvrant l'outre-mer) est choisi au cadrage. `KAZERN_SMS_BACKEND`
  désigne la classe ; la classe console sert au développement et à la recette.
- Push : Web Push standard (RFC 8030, chiffrement RFC 8291, authentification VAPID RFC 8292),
  écrit en interne sur `cryptography` pour éviter une dépendance supplémentaire.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import struct
import time
import urllib.error
import urllib.request
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.module_loading import import_string

journal = logging.getLogger("kazern.notifications")


class ErreurEnvoi(Exception):
    """Échec d'envoi ; `definitif` indique un abonnement ou un numéro à oublier."""

    def __init__(self, message, definitif=False):
        super().__init__(message)
        self.definitif = definitif


# --- SMS -------------------------------------------------------------------------------------


class FournisseurSMS:
    def envoyer(self, numero: str, texte: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class SMSConsole(FournisseurSMS):
    """Écrit le SMS dans le journal : développement, recette, ou tant qu'aucun fournisseur n'est contractualisé."""

    envoyes: list[tuple[str, str]] = []

    def envoyer(self, numero, texte):
        SMSConsole.envoyes.append((numero, texte))
        # RF-27 (CA-27b) : ni lien signé ni numéro complet dans les journaux.
        journal.info("SMS vers %s : %s", masquer_numero(numero), masquer_liens(texte))
        return f"console-{len(SMSConsole.envoyes)}"


_LIEN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def masquer_liens(texte: str) -> str:
    return _LIEN.sub("[lien masqué]", texte)


def masquer_numero(numero: str) -> str:
    """Seuls les deux derniers chiffres restent visibles."""
    return "*" * max(len(numero) - 2, 0) + numero[-2:] if len(numero) > 2 else "**"


@lru_cache
def fournisseur_sms() -> FournisseurSMS:
    return import_string(settings.KAZERN_SMS_BACKEND)()


def normaliser_numero(numero: str) -> str:
    """Numéro au format international ; indicatif Guyane par défaut (06 94 → +594 694)."""
    chiffres = "".join(c for c in numero if c.isdigit() or c == "+")
    if chiffres.startswith("+"):
        return chiffres
    if chiffres.startswith("00"):
        return "+" + chiffres[2:]
    if chiffres.startswith("0") and len(chiffres) == 10:
        return settings.KAZERN_SMS_INDICATIF + chiffres[1:]
    return chiffres


# --- Web Push ----------------------------------------------------------------------------------


def _b64(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).rstrip(b"=").decode()


def _deb64(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def _hkdf(sel: bytes, ikm: bytes, info: bytes, longueur: int) -> bytes:
    prk = hmac.new(sel, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:longueur]


def chiffrer_push(charge: bytes, p256dh: str, auth: str, sel: bytes | None = None, cle_ephemere=None) -> bytes:
    """Corps chiffré aes128gcm (RFC 8291 + RFC 8188), un seul enregistrement."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    ua_public = _deb64(p256dh)
    secret_auth = _deb64(auth)
    cle_ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    cle_ephemere = cle_ephemere or ec.generate_private_key(ec.SECP256R1())
    as_public = cle_ephemere.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    secret_ecdh = cle_ephemere.exchange(ec.ECDH(), cle_ua)
    ikm = _hkdf(secret_auth, secret_ecdh, b"WebPush: info\x00" + ua_public + as_public, 32)
    sel = sel or os.urandom(16)
    cek = _hkdf(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sel, ikm, b"Content-Encoding: nonce\x00", 12)
    chiffre = AESGCM(cek).encrypt(nonce, charge + b"\x02", None)
    entete = sel + struct.pack("!L", 4096) + bytes([len(as_public)]) + as_public
    return entete + chiffre


def _cle_vapid():
    from cryptography.hazmat.primitives.asymmetric import ec

    brute = _deb64(settings.KAZERN_VAPID_PRIVEE)
    return ec.derive_private_key(int.from_bytes(brute, "big"), ec.SECP256R1())


def cle_publique_vapid() -> str:
    from cryptography.hazmat.primitives import serialization

    if not settings.KAZERN_VAPID_PRIVEE:
        return ""
    publique = (
        _cle_vapid()
        .public_key()
        .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )
    return _b64(publique)


def jeton_vapid(endpoint: str, maintenant: int | None = None) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    morceaux = urlsplit(endpoint)
    entete = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    revendications = {
        "aud": f"{morceaux.scheme}://{morceaux.netloc}",
        "exp": (maintenant or int(time.time())) + 12 * 3600,
        "sub": settings.KAZERN_VAPID_CONTACT,
    }
    corps = _b64(json.dumps(revendications, separators=(",", ":")).encode())
    signature = _cle_vapid().sign(f"{entete}.{corps}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(signature)
    return f"{entete}.{corps}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def envoyer_push(abonnement, donnees: dict, ttl: int = 3600, urgent: bool = False) -> int:
    if not settings.KAZERN_VAPID_PRIVEE:
        raise ErreurEnvoi("clés VAPID non configurées")
    corps = chiffrer_push(json.dumps(donnees).encode(), abonnement.p256dh, abonnement.auth)
    requete = urllib.request.Request(  # noqa: S310 — URL https fournie par le navigateur de l'agent
        abonnement.endpoint,
        data=corps,
        method="POST",
        headers={
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl),
            "Urgency": "high" if urgent else "normal",
            "Authorization": f"vapid t={jeton_vapid(abonnement.endpoint)}, k={cle_publique_vapid()}",
        },
    )
    if not abonnement.endpoint.startswith("https://"):
        raise ErreurEnvoi("point de terminaison non sécurisé", definitif=True)
    try:
        with urllib.request.urlopen(requete, timeout=10) as reponse:  # noqa: S310
            return reponse.status
    except urllib.error.HTTPError as erreur:
        raise ErreurEnvoi(f"HTTP {erreur.code}", definitif=erreur.code in (404, 410)) from erreur
    except OSError as erreur:
        raise ErreurEnvoi(str(erreur)[:200]) from erreur
