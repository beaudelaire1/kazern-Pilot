"""Lecture typée des variables d'environnement.

Aucun secret n'est stocké dans le dépôt (spec 17.2) : tout vient de l'environnement,
renseigné dans Coolify en production et dans un fichier `.env` en développement.
"""

import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

VRAI = {"1", "true", "yes", "on", "oui", "vrai"}


def charger_fichier_env(chemin: Path) -> None:
    """Charge un fichier `.env` simple (CLE=valeur) sans écraser l'environnement."""
    if not chemin.is_file():
        return
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        os.environ.setdefault(cle.strip(), valeur.strip().strip("'\""))


def chaine(cle: str, defaut: str | None = None) -> str:
    valeur = os.environ.get(cle, defaut)
    if valeur is None:
        raise RuntimeError(f"Variable d'environnement obligatoire manquante : {cle}")
    return valeur


def booleen(cle: str, defaut: bool = False) -> bool:
    valeur = os.environ.get(cle)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in VRAI


def entier(cle: str, defaut: int) -> int:
    valeur = os.environ.get(cle)
    return defaut if valeur in (None, "") else int(valeur)


def liste(cle: str, defaut: str = "") -> list[str]:
    return [element.strip() for element in os.environ.get(cle, defaut).split(",") if element.strip()]


def base_de_donnees(url: str) -> dict:
    """Convertit une URL `postgres://user:mdp@hote:5432/base?sslmode=require` en réglage Django."""
    analyse = urlparse(url)
    if analyse.scheme == "sqlite":
        nom = analyse.path[1:] if analyse.path.startswith("//") else analyse.path.lstrip("/")
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": nom or ":memory:"}
    if analyse.scheme not in {"postgres", "postgresql", "pgsql"}:
        raise RuntimeError(f"Moteur de base de données non pris en charge : {analyse.scheme}")
    options = {cle: valeurs[-1] for cle, valeurs in parse_qs(analyse.query).items()}
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(analyse.path.lstrip("/")),
        "USER": unquote(analyse.username or ""),
        "PASSWORD": unquote(analyse.password or ""),
        "HOST": analyse.hostname or "",
        "PORT": str(analyse.port or ""),
        "OPTIONS": options,
    }
