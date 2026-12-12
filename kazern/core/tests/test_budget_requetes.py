"""Budget de requêtes SQL des pages courantes, sur les données de démonstration.

Une page qui dépasse son budget a pris une requête par ligne (N+1) : le test le signale
avant que l'application ralentisse. Les budgets sont mesurés, avec une petite marge.
Mesure : scratchpad `mesure.py` (voir plan.md, § 3).
"""

from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from conftest import connecter

pytestmark = pytest.mark.django_db

# Mesuré le 2026-12-09 après correction, plus une marge de 3. À abaisser à chaque passe (P6 : accueil du chef 70 → 49).
BUDGETS = {
    # Accueil du chef : +1 requête fixe (P9.2), les séances de formation comptées comme indisponibilités.
    "chef": {"/": 54, "/planning/": 27, "/materiel/": 22, "/personnel/": 17, "/rh/": 46},
    # Garde : mesuré le 2026-12-11, compte « garde » sur la feuille de garde du jour (droits de saisie évalués).
    # Le 2026-12-09 il n'était pas de garde : la page s'arrêtait avant l'éligibilité. Un N+1 sur les droits de
    # saisie (133 et 202 requêtes) a été corrigé : contexte d'éligibilité et postes chargés une fois par page.
    "garde": {"/": 50, "/verifications/": 44, "/verifications/faire/": 39, "/confirmations/": 24},
    "agent": {"/": 30, "/planning/": 27, "/personnel/mes-competences/": 36},
    "rh": {"/rh/": 51, "/rh/formations/": 44},
}


def test_budget_de_requetes_des_pages_courantes(client):
    call_command("donnees_demo", stdout=StringIO())
    depassements = []
    for nom, pages in BUDGETS.items():
        connecter(client, get_user_model().objects.get(username=nom))
        client.get("/")  # échauffement de la session
        for url, budget in pages.items():
            with CaptureQueriesContext(connection) as requetes:
                reponse = client.get(url)
            assert reponse.status_code == 200, (nom, url, reponse.status_code)
            if len(requetes) > budget:
                depassements.append(f"{nom} {url} : {len(requetes)} requêtes (budget {budget})")
    assert not depassements, "\n".join(depassements)
