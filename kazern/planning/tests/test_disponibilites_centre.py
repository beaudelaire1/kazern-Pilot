"""Demande du 12/12 : le chef voit, jour par jour et créneau par créneau, qui s'est déclaré disponible."""

from datetime import time, timedelta

import pytest
from dateutil.relativedelta import relativedelta
from django.urls import reverse

from conftest import connecter
from kazern.comptes.models import Role
from kazern.planning import selectors, services

from .conftest import MOIS

pytestmark = pytest.mark.django_db
AVANT = MOIS - relativedelta(months=2)
URL = reverse("planning:disponibilites_centre")


def _declarer(centre):
    a, b = centre["agents"][:2]
    jour = MOIS + timedelta(days=2)
    services.basculer_disponibilite(a, centre["cis"], centre["modele"], jour, True, AVANT)
    # b couvre la garde 24 h par deux plages jour + nuit.
    services.ajouter_plage(b, centre["cis"], jour, "jour", aujourd_hui=AVANT)
    services.ajouter_plage(b, centre["cis"], jour, "nuit", aujourd_hui=AVANT)
    # Une plage partielle ne compte pas.
    services.ajouter_plage(
        centre["agents"][2], centre["cis"], jour, "libre", heure_debut=time(8), heure_fin=time(12), aujourd_hui=AVANT
    )
    return jour


def test_disponibles_du_mois(centre):
    jour = _declarer(centre)
    jours, agents = selectors.disponibles_du_mois(centre["cis"], MOIS)
    assert len(jours) == (MOIS + relativedelta(months=1) - MOIS).days
    assert set(centre["agents"]) <= set(agents)
    lignes = {j.jour: j.lignes for j in jours}
    ((modele, presents),) = lignes[jour]
    assert modele == centre["modele"]
    assert presents == sorted(centre["agents"][:2], key=lambda a: (a.nom, a.prenom))
    assert lignes[jour + timedelta(days=1)][0][1] == []
    # L'astreinte est une autre nature.
    jours, _ = selectors.disponibles_du_mois(centre["cis"], MOIS, "astreinte")
    assert all(not presents for j in jours for _, presents in j.lignes)


@pytest.mark.parametrize("role", [Role.CHEF_CENTRE, Role.CHEF_GARDE])
def test_le_chef_voit_les_disponibles(client, centre, fabrique, role):
    _declarer(centre)
    utilisateur = centre["chef"] if role == Role.CHEF_CENTRE else fabrique.utilisateur(role, cis=centre["cis"])
    connecter(client, utilisateur)
    page = client.get(URL, {"cis": centre["cis"].pk, "mois": f"{MOIS:%Y-%m}"})
    assert page.status_code == 200
    contenu = page.content.decode()
    a, b, c = centre["agents"][:3]
    assert a.nom.upper() in contenu and b.nom.upper() in contenu
    assert c.nom.upper() in contenu  # dans le filtre par agent seulement
    assert "Aucune déclaration" in contenu


def test_filtre_par_agent(client, centre):
    jour = _declarer(centre)
    connecter(client, centre["chef"])
    a, c = centre["agents"][0], centre["agents"][2]
    page = client.get(URL, {"cis": centre["cis"].pk, "mois": f"{MOIS:%Y-%m}", "agent": a.pk})
    jours = page.context["jours"]
    assert [j.jour for j in jours] == [jour]
    page = client.get(URL, {"cis": centre["cis"].pk, "mois": f"{MOIS:%Y-%m}", "agent": c.pk})
    assert page.context["jours"] == []
    assert "ne s'est déclaré disponible sur aucune garde" in page.content.decode()


def test_un_agent_n_a_pas_acces(client, centre):
    connecter(client, centre["agents"][0].utilisateur)
    assert client.get(URL, {"cis": centre["cis"].pk}).status_code == 403


def test_la_page_personnelle_renvoie_le_chef_vers_la_vue_du_centre(client, centre):
    connecter(client, centre["chef"])
    page = client.get(reverse("planning:disponibilites"), {"cis": centre["cis"].pk, "mois": f"{MOIS:%Y-%m}"})
    assert URL in page.content.decode()
