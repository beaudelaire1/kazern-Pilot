"""Déconnexion après inactivité et confirmation de déconnexion (P10.4)."""

import time

import pytest
from django.urls import reverse

from conftest import connecter
from kazern.comptes import inactivite
from kazern.comptes.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def agent(fabrique, org):
    return fabrique.utilisateur(Role.AGENT, cis=org["a"])


def _vieillir(client, secondes):
    session = client.session
    session[inactivite.CLE] = int(time.time()) - secondes
    session.save()


def test_activite_notee_puis_session_fermee_apres_la_limite(client, agent, settings):
    settings.KAZERN_INACTIVITE_MINUTES = 20
    connecter(client, agent)
    assert client.get("/").status_code == 200
    assert client.session[inactivite.CLE] >= int(time.time()) - 2
    _vieillir(client, 19 * 60)  # 19 minutes : toujours connecté
    assert client.get("/").status_code == 200
    _vieillir(client, 21 * 60)
    reponse = client.get("/personnel/mes-competences/")
    assert reponse.status_code == 302 and reponse["Location"].startswith(reverse("comptes:connexion"))
    assert "_auth_user_id" not in client.session
    assert client.get("/").status_code == 302  # plus connecté


def test_limite_parametrable(client, agent, settings):
    settings.KAZERN_INACTIVITE_MINUTES = 5
    connecter(client, agent)
    client.get("/")
    _vieillir(client, 6 * 60)
    assert client.get("/").status_code == 302


def test_htmx_redirige_vers_la_connexion(client, agent):
    connecter(client, agent)
    client.get("/")
    _vieillir(client, 25 * 60)
    reponse = client.get("/", HTTP_HX_REQUEST="true")
    assert reponse.status_code == 204 and reponse["HX-Redirect"].startswith(reverse("comptes:connexion"))


def test_prolonger(client, agent):
    connecter(client, agent)
    client.get("/")
    _vieillir(client, 10 * 60)
    reponse = client.post(reverse("comptes:prolonger"))
    assert reponse.json() == {"connecte": True, "restant": 20 * 60}
    assert client.session[inactivite.CLE] >= int(time.time()) - 2
    _vieillir(client, 30 * 60)
    reponse = client.post(reverse("comptes:prolonger"))
    assert reponse.status_code == 401 and reponse.json()["connecte"] is False
    assert client.get(reverse("comptes:prolonger")).status_code in (302, 405)


def test_page_porte_l_avertissement_et_la_confirmation(client, agent, settings):
    settings.KAZERN_INACTIVITE_MINUTES = 20
    connecter(client, agent)
    html = client.get("/").content.decode()
    assert 'data-inactivite-secondes="1200"' in html and "data-modale-inactivite" in html
    assert "js/session.js" in html and "data-formulaire-deconnexion" in html
    assert 'data-confirmer-titre="Se déconnecter ?"' in html
    # La déconnexion reste un POST.
    assert client.post(reverse("comptes:deconnexion")).status_code == 302
    assert "_auth_user_id" not in client.session
