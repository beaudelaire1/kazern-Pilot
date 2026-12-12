"""Captures d'écran réelles des pages, pour relecture visuelle (hors suite normale).

Lancement : KAZERN_CAPTURES="chef:/,/personnel/;agent:/" pytest kazern/core/tests/test_captures.py
Une page peut viser un objet de la démonstration : {type:VSAV} devient la clé du type d'engin VSAV.
Chaque page est rendue par un vrai serveur (CSS, JS, polices), connectée avec un compte de la
démonstration, à 1440 px et 390 px, en clair et en sombre. Les images vont dans
docs/captures/<date>/ (ou KAZERN_CAPTURES_DOSSIER).
"""

import os
import re
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

DEMANDE = os.environ.get("KAZERN_CAPTURES", "")
LARGEURS = {"1440": (1440, 900), "390": (390, 844)}

pytestmark = [
    pytest.mark.skipif(not DEMANDE, reason="captures à la demande (KAZERN_CAPTURES)"),
    pytest.mark.django_db(transaction=True),
]


def _demandes() -> list[tuple[str, list[str]]]:
    resultat = []
    for bloc in filter(None, DEMANDE.split(";")):
        compte, _, pages = bloc.partition(":")
        resultat.append((compte.strip(), [p.strip() for p in pages.split(",") if p.strip()]))
    return resultat


def _cookie_de_session(username: str) -> str:
    client = Client()
    client.force_login(get_user_model().objects.get(username=username))
    session = client.session
    session["kp_2fa"] = True  # la seconde étape est éprouvée par ses propres tests
    session.save()
    return client.cookies[settings.SESSION_COOKIE_NAME].value


def _resoudre(chemin: str) -> str:
    from kazern.materiel.models import TypeEngin

    return re.sub(r"\{type:([A-Z0-9]+)\}", lambda m: str(TypeEngin.objects.get(code=m.group(1)).pk), chemin)


def _nom(compte: str, page: str) -> str:
    return f"{compte}_{re.sub(r'[^a-z0-9]+', '-', page.lower()).strip('-') or 'accueil'}"


def test_captures(live_server):
    call_command("donnees_demo", stdout=StringIO())
    dossier = Path(
        os.environ.get("KAZERN_CAPTURES_DOSSIER") or settings.BASE_DIR / "docs" / "captures" / str(timezone.localdate())
    )
    dossier.mkdir(parents=True, exist_ok=True)
    cookies = {compte: _cookie_de_session(compte) for compte, _ in _demandes()}

    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # Playwright synchrone tourne dans une boucle asyncio
    from playwright.sync_api import sync_playwright

    erreurs = []
    with sync_playwright() as p:
        navigateur = p.chromium.launch(channel="chrome")
        for compte, pages in _demandes():
            for largeur, (w, h) in LARGEURS.items():
                for theme in ("light", "dark"):
                    contexte = navigateur.new_context(
                        viewport={"width": w, "height": h}, color_scheme=theme, device_scale_factor=1
                    )
                    contexte.add_cookies(
                        [{"name": settings.SESSION_COOKIE_NAME, "value": cookies[compte], "url": live_server.url}]
                    )
                    page = contexte.new_page()
                    page.on("pageerror", lambda e, c=compte: erreurs.append(f"{c}: {e}"))
                    page.on(
                        "console",
                        lambda m, c=compte: erreurs.append(f"{c}: {m.text}") if m.type == "error" else None,
                    )
                    for chemin in pages:
                        page.goto(live_server.url + _resoudre(chemin), wait_until="networkidle")
                        page.wait_for_timeout(700)  # animations des graphiques
                        page.screenshot(
                            path=str(dossier / f"{_nom(compte, chemin)}_{largeur}_{theme}.png"), full_page=True
                        )
                    contexte.close()
        navigateur.close()
    print("\n".join(erreurs) or "aucune erreur console")
