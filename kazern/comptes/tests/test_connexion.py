import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture
def agent(django_user_model):
    return django_user_model.objects.create_user("agent", password="un-mot-de-passe-solide")


def test_connexion_reussie(client, agent):
    reponse = client.post(reverse("comptes:connexion"), {"username": "agent", "password": "un-mot-de-passe-solide"})
    assert reponse.status_code == 302
    assert reponse["Location"] == reverse("core:accueil")


def test_message_d_erreur_qui_dit_quoi_corriger(client, agent):
    reponse = client.post(reverse("comptes:connexion"), {"username": "agent", "password": "faux"})
    assert "Vérifiez la saisie" in reponse.content.decode()


def test_verrouillage_apres_tentatives_repetees(client, agent, settings):
    settings.KAZERN_CONNEXION_ESSAIS_MAX = 3
    for _ in range(3):
        client.post(reverse("comptes:connexion"), {"username": "agent", "password": "faux"})
    # Même avec le bon mot de passe, le compte reste verrouillé pendant la temporisation.
    reponse = client.post(reverse("comptes:connexion"), {"username": "agent", "password": "un-mot-de-passe-solide"})
    assert reponse.status_code == 200
    assert "Trop de tentatives" in reponse.content.decode()


def test_deconnexion_en_post(client, agent):
    client.force_login(agent)
    reponse = client.post(reverse("comptes:deconnexion"))
    assert reponse.status_code == 302
    assert "_auth_user_id" not in client.session


def test_identifiant_public_non_sequentiel(agent):
    assert agent.uid is not None and str(agent.uid) != str(agent.pk)
