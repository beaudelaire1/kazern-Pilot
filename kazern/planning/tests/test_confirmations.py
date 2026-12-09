"""Confirmation de présence (spec 5, 21.5, 21.6 : lien inutilisable deux fois, expiré ou altéré)."""

from datetime import timedelta

import pytest
from django.urls import reverse

from conftest import connecter
from kazern.comptes.models import Role
from kazern.notifications.models import Notification
from kazern.planning import confirmations, services
from kazern.planning.models import AffectationGarde, Confirmation, JetonConfirmation

from .conftest import _planning


@pytest.fixture
def garde(centre, fabrique):
    """Une garde publiée tenue par l'agent 0, un chef de garde dans le centre."""
    planning = _planning(centre)
    creneau = planning.creneaux.order_by("debut")[3]
    affectation = services.affecter(creneau, centre["engin"], centre["postes"][0], centre["agents"][0], centre["chef"])
    services.publier(planning, centre["chef"])
    chef_garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=centre["cis"])
    return {"affectation": affectation, "creneau": creneau, "chef_garde": chef_garde, **centre}


def _demander(garde, heures_avant=48):
    confirmations.traiter_confirmations(garde["creneau"].debut - timedelta(hours=heures_avant))
    return Confirmation.objects.get(agent=garde["agents"][0])


def test_pas_de_demande_avant_j_moins_x(garde):
    bilan = confirmations.traiter_confirmations(garde["creneau"].debut - timedelta(days=4))
    assert bilan["demandes"] == 0 and not Confirmation.objects.exists()


def test_demande_a_j_moins_x_avec_notification_et_liens(garde):
    c = _demander(garde)
    assert c.etat == Confirmation.Etat.ATTENTE
    assert JetonConfirmation.objects.filter(confirmation=c).count() == 2
    notification = Notification.objects.get(destinataire=garde["agents"][0].utilisateur, categorie="confirmation")
    assert notification.lien == reverse("planning:confirmation", args=[c.pk])
    # Rejouer la tâche ne crée pas de doublon.
    confirmations.traiter_confirmations(garde["creneau"].debut - timedelta(hours=47))
    assert Confirmation.objects.count() == 1


def test_relance_veille_puis_non_confirmee_a_h_moins_y(garde):
    c = _demander(garde)
    confirmations.traiter_confirmations(c.debut - timedelta(hours=20))
    c.refresh_from_db()
    assert c.relance_veille_le is not None and c.etat == Confirmation.Etat.ATTENTE
    confirmations.traiter_confirmations(c.debut - timedelta(hours=5))
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.NON_CONFIRMEE
    assert Notification.objects.filter(
        destinataire=garde["chef_garde"], titre="Garde non confirmée", critique=True
    ).exists()


def _jeton(c, action):
    return confirmations.creer_jeton(c, action)


def test_lien_signe_usage_unique(client, garde):
    c = _demander(garde)
    jeton = _jeton(c, "oui")
    url = reverse("confirmer_lien", args=[jeton])
    page = client.get(url)
    assert page.status_code == 200
    assert garde["agents"][0].nom.encode() not in page.content  # aucune donnée exposée
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.ATTENTE  # un GET ne consomme rien
    assert client.post(url).status_code == 200
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.CONFIRMEE and c.canal_reponse == "lien"
    assert client.post(url).status_code == 410  # deuxième usage refusé


def test_lien_altere_ou_expire(client, garde):
    c = _demander(garde)
    jeton = _jeton(c, "oui")
    charge, signature = jeton.split(".")
    altere = jeton.replace(charge, charge[:-2] + ("AA" if not charge.endswith("AA") else "BB"))
    assert client.get(reverse("confirmer_lien", args=[altere])).status_code == 410
    assert client.get(reverse("confirmer_lien", args=[charge + ".xx"])).status_code == 410
    assert confirmations.verifier_jeton(jeton, maintenant=c.debut + timedelta(minutes=1)) is None


def test_refus_libere_le_poste_et_propose_des_remplacants(client, garde):
    c = _demander(garde)
    jeton = _jeton(c, "non")
    reponse = client.post(reverse("confirmer_lien", args=[jeton]), {"motif": "Travail"})
    assert reponse.status_code == 200
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.REFUSEE and c.motif == "Travail"
    assert not AffectationGarde.objects.filter(pk=garde["affectation"].pk).exists()
    alerte = Notification.objects.get(destinataire=garde["chef_garde"], titre="Garde refusée : poste libéré")
    assert "Remplaçants possibles" in alerte.message and garde["agents"][1].nom.upper() in alerte.message
    assert garde["agents"][0].nom.upper() not in alerte.message.split("Remplaçants possibles")[1]
    # Le chef affecte un remplaçant : la confirmation passe à « remplacée ».
    services.affecter(garde["creneau"], garde["engin"], garde["postes"][0], garde["agents"][1], garde["chef"])
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.REMPLACEE


def test_ecran_unique_de_confirmation(client, garde):
    c = _demander(garde)
    agent = garde["agents"][0]
    connecter(client, agent.utilisateur)
    url = reverse("planning:confirmation", args=[c.pk])
    assert client.get(url).status_code == 200
    assert client.post(url, {"reponse": "oui"}).status_code == 302
    c.refresh_from_db()
    assert c.etat == Confirmation.Etat.CONFIRMEE
    # Les rappels non lus sont soldés : pas de repli SMS après réponse.
    assert not Notification.objects.filter(
        destinataire=agent.utilisateur, lue_le__isnull=True, categorie="confirmation"
    ).exists()


def test_confirmation_d_un_autre_agent_refusee(client, garde):
    c = _demander(garde)
    connecter(client, garde["agents"][1].utilisateur)
    assert client.get(reverse("planning:confirmation", args=[c.pk])).status_code == 403


def test_tableau_de_suivi(client, garde):
    c = _demander(garde)
    connecter(client, garde["chef_garde"])
    reponse = client.get(reverse("confirmations:suivi") + "?periode=336")
    assert reponse.status_code == 200
    connecter(client, garde["agents"][0].utilisateur)
    assert client.get(reverse("confirmations:suivi")).status_code == 302
    assert c.etat == Confirmation.Etat.ATTENTE


def test_relance_manuelle_par_le_chef(client, garde):
    c = _demander(garde)
    connecter(client, garde["chef_garde"])
    avant = Notification.objects.filter(destinataire=garde["agents"][0].utilisateur).count()
    client.post(reverse("confirmations:relancer", args=[c.pk]), {"retour": "https://ailleurs.example/"})
    assert Notification.objects.filter(destinataire=garde["agents"][0].utilisateur).count() == avant + 1
