"""Chiffrement par champ (spec 17.2 : aptitude, coordonnées, documents, secrets).

Clés Fernet fournies par `KAZERN_CLES_CHIFFREMENT` (liste séparée par des virgules) :
la première chiffre, toutes déchiffrent, ce qui permet la rotation sans migration.
"""

import base64
import hashlib
import json
from functools import cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models

PREFIXE = "kp1:"


@cache
def _fernet() -> MultiFernet:
    cles = list(settings.KAZERN_CLES_CHIFFREMENT)
    if not cles:
        if not settings.DEBUG:
            raise ImproperlyConfigured("KAZERN_CLES_CHIFFREMENT est obligatoire en production.")
        # Développement uniquement : clé dérivée de SECRET_KEY.
        cles = [base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest()).decode()]
    return MultiFernet([Fernet(cle.encode()) for cle in cles])


def chiffrer(texte: str) -> str:
    return PREFIXE + _fernet().encrypt(texte.encode()).decode()


def dechiffrer(valeur: str) -> str:
    if not valeur.startswith(PREFIXE):
        raise ValueError("Valeur non chiffrée")
    try:
        return _fernet().decrypt(valeur[len(PREFIXE) :].encode()).decode()
    except InvalidToken as erreur:
        raise ValueError("Déchiffrement impossible : clé inconnue ou valeur altérée") from erreur


def chiffrer_octets(donnees: bytes) -> bytes:
    return _fernet().encrypt(donnees)


def dechiffrer_octets(donnees: bytes) -> bytes:
    return _fernet().decrypt(donnees)


class ChampTexteChiffre(models.TextField):
    """Texte stocké chiffré ; jamais interrogeable en base (pas de filtre possible)."""

    def get_prep_value(self, value):
        if value in (None, ""):
            return value
        return chiffrer(str(value))

    def from_db_value(self, value, expression, connection):
        if value in (None, ""):
            return value
        return dechiffrer(value)

    def to_python(self, value):
        if isinstance(value, str) and value.startswith(PREFIXE):
            return dechiffrer(value)
        return value


class ChampJSONChiffre(models.TextField):
    """Valeur JSON stockée chiffrée."""

    def get_prep_value(self, value):
        if value is None:
            return None
        return chiffrer(json.dumps(value, ensure_ascii=False))

    def from_db_value(self, value, expression, connection):
        if value is None:
            return None
        return json.loads(dechiffrer(value))

    def to_python(self, value):
        if isinstance(value, str):
            if value.startswith(PREFIXE):
                return json.loads(dechiffrer(value))
            return json.loads(value)
        return value

    def value_to_string(self, obj):
        return json.dumps(self.value_from_object(obj))
