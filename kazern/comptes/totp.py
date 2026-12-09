"""TOTP RFC 6238 (SHA-1, 6 chiffres, 30 s), compatible avec les applications d'authentification."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

PAS = 30
CHIFFRES = 6


def nouveau_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, compteur: int) -> str:
    cle = base64.b32decode(secret + "=" * (-len(secret) % 8))
    condensat = hmac.new(cle, struct.pack(">Q", compteur), hashlib.sha1).digest()
    decalage = condensat[-1] & 0x0F
    valeur = struct.unpack(">I", condensat[decalage : decalage + 4])[0] & 0x7FFFFFFF
    return str(valeur % 10**CHIFFRES).zfill(CHIFFRES)


def code_courant(secret: str, instant: float | None = None) -> str:
    return _code(secret, int((instant or time.time()) // PAS))


def verifier(secret: str, code: str, dernier_pas: int = 0, instant: float | None = None, tolerance: int = 1):
    """Renvoie le pas accepté, ou None. Refuse tout pas déjà utilisé (anti-rejeu)."""
    code = "".join(c for c in code if c.isdigit())
    if len(code) != CHIFFRES:
        return None
    pas_courant = int((instant or time.time()) // PAS)
    for pas in range(pas_courant - tolerance, pas_courant + tolerance + 1):
        if pas > dernier_pas and hmac.compare_digest(_code(secret, pas), code):
            return pas
    return None


def uri_provisionnement(secret: str, compte: str, emetteur: str) -> str:
    return (
        f"otpauth://totp/{quote(emetteur)}:{quote(compte)}?secret={secret}&issuer={quote(emetteur)}&digits=6&period=30"
    )
