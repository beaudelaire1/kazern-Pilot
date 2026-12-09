"""Limitation des tentatives de connexion (spec 1.2 : verrouillage progressif)."""

import hashlib

from django.conf import settings
from django.core.cache import cache


def _cle(identifiant: str, adresse_ip: str) -> str:
    empreinte = hashlib.sha256(f"{identifiant.lower()}|{adresse_ip}".encode()).hexdigest()
    return f"kp:connexion:{empreinte}"


def est_verrouille(identifiant: str, adresse_ip: str) -> bool:
    return cache.get(_cle(identifiant, adresse_ip), 0) >= settings.KAZERN_CONNEXION_ESSAIS_MAX


def enregistrer_echec(identifiant: str, adresse_ip: str) -> int:
    cle = _cle(identifiant, adresse_ip)
    essais = cache.get(cle, 0) + 1
    # Verrou progressif : la durée double à chaque série d'échecs supplémentaire.
    depassement = max(0, essais - settings.KAZERN_CONNEXION_ESSAIS_MAX)
    duree = settings.KAZERN_CONNEXION_VERROU_SECONDES * (2 ** min(depassement, 6))
    cache.set(cle, essais, timeout=duree)
    return essais


def reinitialiser(identifiant: str, adresse_ip: str) -> None:
    cache.delete(_cle(identifiant, adresse_ip))
