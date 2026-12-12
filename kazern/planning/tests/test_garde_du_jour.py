"""RF-35 (demande du porteur, 12/12/2026) : le chef de garde modifie la garde du jour."""

from datetime import timedelta

import pytest
from django.urls import reverse

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.planning import garde_du_jour, selectors, services
from kazern.planning.models import AffectationGarde, IndisponibiliteGarde

from .conftest import _planning

pytestmark = pytest.mark.django_db


@pytest.fixture
def garde(centre, fabrique, horloge):
    """Planning publié ; l'horloge est placée deux heures après le début de la 3e garde du mois."""
    planning = _planning(centre)
    services.publier(planning, centre["chef"])
    creneaux = list(planning.creneaux.order_by("debut"))
    en_cours = creneaux[2]
    horloge(en_cours.debut + timedelta(hours=2))
    chef_garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=centre["cis"])
    return {
        **centre,
        "planning": planning,
        "en_cours": en_cours,
        "passee": creneaux[1],
        "demain": creneaux[3],
        "chef_garde": chef_garde,
    }


def _affecter(client, garde, agent, **donnees):
    return client.post(
        reverse("planning:affecter", args=[garde["en_cours"].pk]),
        {"engin": garde["engin"].pk, "poste": garde["postes"][1].pk, "agent": agent.pk, **donnees},
    )


def test_le_chef_de_garde_ajoute_un_agent_compte_a_partir_de_l_ajout(client, garde):
    """CA-35a/b : ajout sur un poste libre de la garde en cours, mêmes contrôles, début à l'heure d'ajout."""
    connecter(client, garde["chef_garde"])
    candidats = client.get(
        reverse("planning:candidats", args=[garde["en_cours"].pk])
        + f"?engin={garde['engin'].pk}&poste={garde['postes'][1].pk}"
    )
    assert candidats.status_code == 200
    agent = garde["agents"][0]
    _affecter(client, garde, agent, justification="Rappel en renfort de garde")
    affectation = AffectationGarde.objects.get(creneau=garde["en_cours"], poste=garde["postes"][1])
    assert affectation.agent == agent
    assert affectation.debut > garde["en_cours"].debut + timedelta(hours=1, minutes=59)
    assert EvenementAudit.objects.filter(objet_id=str(affectation.pk), action="creation").exists()


def test_renfort_ajoute_depuis_le_creneau(client, garde):
    connecter(client, garde["chef_garde"])
    page = client.get(reverse("planning:candidats", args=[garde["en_cours"].pk]) + "?renfort=1")
    assert page.status_code == 200 and "Renfort sur la garde" in page.content.decode()
    client.post(
        reverse("planning:affecter", args=[garde["en_cours"].pk]),
        {"renfort": "1", "agent": garde["agents"][1].pk, "justification": "Renfort"},
    )
    assert AffectationGarde.objects.filter(creneau=garde["en_cours"], poste=None, agent=garde["agents"][1]).exists()


def test_present_mais_indisponible_pose_affiche_puis_leve(client, garde):
    """CA-35c : motif, affichage sur la feuille du jour, décompte par engin, levée."""
    affectation = services.affecter(
        garde["en_cours"], garde["engin"], garde["postes"][0], garde["agents"][2], garde["chef"], "test"
    )
    connecter(client, garde["chef_garde"])
    url = reverse("planning:indisponible", args=[affectation.pk])
    client.post(url, {"motif": "caserne", "precision": "Réception livraison"})
    indispo = IndisponibiliteGarde.objects.get(affectation=affectation)
    assert indispo.fin is None and indispo.libelle == "Réception livraison"
    engins, _ = selectors.armement(garde["en_cours"])
    assert engins[0].indisponibles == 1

    jour = garde["en_cours"].debut.astimezone(garde["en_cours"].debut.tzinfo).date()
    feuille = client.get(reverse("planning:jour") + f"?cis={garde['cis'].pk}&jour={jour:%Y-%m-%d}")
    assert "Présent, indisponible : Réception livraison" in feuille.content.decode()
    assert "Modifier la garde" in feuille.content.decode()

    client.post(url, {"lever": "1"})
    indispo.refresh_from_db()
    assert indispo.fin is not None and indispo.levee_par == garde["chef_garde"]
    assert selectors.armement(garde["en_cours"])[0][0].indisponibles == 0


def test_retrait_en_cours_de_garde_exige_un_motif(client, garde):
    """CA-35b : sans motif, refus ; avec motif, retrait journalisé avec le motif."""
    affectation = services.affecter(
        garde["en_cours"], garde["engin"], garde["postes"][0], garde["agents"][3], garde["chef"], "test"
    )
    connecter(client, garde["chef_garde"])
    client.post(reverse("planning:retirer", args=[affectation.pk]), {"motif": ""})
    assert AffectationGarde.objects.filter(pk=affectation.pk).exists()
    client.post(reverse("planning:retirer", args=[affectation.pk]), {"motif": "Malaise, rentré chez lui"})
    assert not AffectationGarde.objects.filter(pk=affectation.pk).exists()
    evenement = EvenementAudit.objects.get(objet_id=str(affectation.pk), action="suppression")
    assert "Malaise" in evenement.apres["motif"] and "en cours de garde" in evenement.apres["motif"]


def test_hors_de_la_garde_du_jour_le_chef_de_garde_est_refuse(client, garde, org, fabrique):
    """CA-35d : garde d'un autre jour, ou autre centre : refus ; la planification garde ses droits."""
    connecter(client, garde["chef_garde"])
    for creneau in (garde["demain"], garde["passee"]):
        url = reverse("planning:candidats", args=[creneau.pk]) + "?renfort=1"
        assert client.get(url).status_code == 403
    assert not garde_du_jour.peut_modifier(garde["chef_garde"], garde["demain"])
    assert garde_du_jour.peut_modifier(garde["chef"], garde["demain"])

    autre = fabrique.utilisateur(Role.CHEF_GARDE, cis=org["b"])
    connecter(client, autre)
    assert client.get(reverse("planning:candidats", args=[garde["en_cours"].pk]) + "?renfort=1").status_code == 403


def test_un_agent_ne_declare_pas_d_indisponibilite(client, garde, fabrique):
    affectation = services.affecter(
        garde["en_cours"], garde["engin"], garde["postes"][0], garde["agents"][4], garde["chef"], "test"
    )
    agent = fabrique.utilisateur(Role.AGENT, cis=garde["cis"])
    connecter(client, agent)
    reponse = client.post(reverse("planning:indisponible", args=[affectation.pk]), {"motif": "caserne"})
    assert reponse.status_code == 403 and not IndisponibiliteGarde.objects.exists()
