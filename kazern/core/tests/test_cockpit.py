"""Poste de pilotage du chef de centre (P6) : contenu, absence de gestes de terrain, requêtes bornées."""

from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.core import cockpit
from kazern.core.temps import instant_local
from kazern.materiel.models import Anomalie, Engin, StatutEngin, TypeEngin
from kazern.planning.models import AffectationGarde, Creneau, ModeleCreneau, ObjectifPOJ, Planning

pytestmark = pytest.mark.django_db


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="FPX", libelle="Fourgon test")
    fpt = Engin.objects.create(cis=cis, type=type_engin, indicatif="FPX 1", ordre=1)
    vsav = Engin.objects.create(
        cis=cis,
        type=type_engin,
        indicatif="VSX 1",
        ordre=2,
        statut=StatutEngin.INDISPONIBLE,
        motif_indisponibilite="Pneu crevé",
    )
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis, first_name="Chef")
    agents = [fabrique.agent(cis) for _ in range(3)]
    aujourd_hui = timezone.localdate()
    modele = ModeleCreneau.objects.create(cis=cis, libelle="Jour", code="J", heure_debut=time(7, 30), duree_heures=12)
    creneaux = []
    for i in range(8):
        jour = aujourd_hui + timedelta(days=i)
        planning, _ = Planning.objects.get_or_create(cis=cis, mois=jour.replace(day=1))
        debut = instant_local(jour, time(7, 30))
        creneaux.append(
            Creneau.objects.create(
                planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=12), regime=modele.regime
            )
        )
    return {
        "cis": cis,
        "fpt": fpt,
        "vsav": vsav,
        "chef": chef,
        "agents": agents,
        "modele": modele,
        "creneaux": creneaux,
        **org,
    }


def _tableau(client, utilisateur):
    connecter(client, utilisateur)
    reponse = client.get(reverse("core:accueil"))
    assert reponse.status_code == 200
    return reponse.context["tableau"], reponse.content.decode()


def test_poj_sans_objectif(client, centre):
    tableau, html = _tableau(client, centre["chef"])
    assert tableau.pilotage and not tableau.poj_configure
    assert "Aucun effectif minimal" in html and reverse("parametrage:nouveau", args=["poj"]) in html


def test_poj_du_jour_et_des_7_jours(client, centre):
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["fpt"].type, effectif_min=2, engins_a_armer=1)
    premier = centre["creneaux"][0]
    for agent in centre["agents"][:2]:
        AffectationGarde.objects.create(
            creneau=premier,
            agent=agent,
            engin=centre["fpt"],
            debut=premier.debut,
            fin=premier.fin,
            regime=premier.regime,
        )
    AffectationGarde.objects.create(
        creneau=centre["creneaux"][1],
        agent=centre["agents"][0],
        engin=centre["fpt"],
        debut=centre["creneaux"][1].debut,
        fin=centre["creneaux"][1].fin,
        regime=premier.regime,
    )
    tableau, html = _tableau(client, centre["chef"])
    assert len(tableau.poj) == 8
    assert [j.manque for j in tableau.poj] == [0, 1, 2, 2, 2, 2, 2, 2]
    # Par type d'engin (H3) : un FPX à armer, le mieux armé des deux est retenu.
    assert tableau.poj[1].cases[0].details == ["FPX : 1/2"]
    tuile = next(t for t in tableau.tuiles if t.libelle == "POJ du jour")
    assert tuile.valeur == 0 and "13 postes manquants sur 8 jours" in tuile.etat_libelle
    assert "FPX : 1/2" in html


def test_engins_alertes_demandes_et_actions(client, centre):
    Anomalie.objects.create(
        cis=centre["cis"], engin=centre["fpt"], titre="Fuite hydraulique", priorite=Anomalie.Priorite.CRITIQUE
    )
    tableau, html = _tableau(client, centre["chef"])
    engins = next(t for t in tableau.tuiles if t.libelle == "Engins disponibles")
    assert engins.valeur == "1/2" and engins.etat == "alerte"
    indispo = next(b for b in tableau.blocs if b.titre == "Engins indisponibles")
    assert [ligne.texte for ligne in indispo.lignes] == ["VSX 1"] and "Pneu crevé" in indispo.lignes[0].detail
    alertes = next(b for b in tableau.blocs if b.titre == "Alertes")
    assert any(ligne.texte == "Fuite hydraulique" for ligne in alertes.lignes)
    assert any(b.titre == "Demandes en attente" for b in tableau.blocs)
    assert reverse("statistiques:index") in html  # P6.3 : accès direct
    assert {a.libelle for a in tableau.actions} >= {"Statistiques", "POJ", "Désigner un chef", "Qui est qui"}


def test_pas_de_geste_de_terrain(client, centre):
    """P6.1 : ni poser une garde ni faire une vérification depuis l'accueil, même de garde ce jour-là."""
    from kazern.personnel.models import Agent

    agent = Agent.objects.get(pk=centre["agents"][0].pk)
    agent.utilisateur = centre["chef"]
    agent.save()
    maintenant = timezone.localtime()
    jour = maintenant.date() if maintenant.time() >= time(7, 30) else maintenant.date() - timedelta(days=1)
    creneau = Creneau.objects.filter(debut=instant_local(jour, time(7, 30))).first() or centre["creneaux"][0]
    creneau.fin = creneau.debut + timedelta(hours=24)
    creneau.save()
    AffectationGarde.objects.create(
        creneau=creneau, agent=agent, engin=centre["fpt"], debut=creneau.debut, fin=creneau.fin, regime=creneau.regime
    )
    _, html = _tableau(client, centre["chef"])
    for interdit in (
        reverse("verifications:choisir_engin"),
        "/verifications/saisie/",
        reverse("planning:jour"),
        "Faire une vérification",
        "Poser une garde",
        "Garde du jour",
    ):
        assert interdit not in html, interdit


def test_tendance():
    assert cockpit.tendance(92, 85, points=True) == ("+7 pts par rapport à la période précédente", "hausse")
    assert cockpit.tendance(3, 5) == ("-2 par rapport à la période précédente", "baisse")
    assert cockpit.tendance(4, 4)[1] == "stable"
    assert cockpit.tendance(None, 4) == ("", "")


def test_requetes_bornees_quel_que_soit_l_effectif(client, centre, fabrique, django_assert_max_num_queries):
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["fpt"].type, effectif_min=2, engins_a_armer=1)
    connecter(client, centre["chef"])
    client.get(reverse("core:accueil"))
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as avant:
        client.get(reverse("core:accueil"))
    for _ in range(15):
        a = fabrique.agent(centre["cis"])
        AffectationGarde.objects.create(
            creneau=centre["creneaux"][2],
            agent=a,
            engin=centre["fpt"],
            debut=centre["creneaux"][2].debut,
            fin=centre["creneaux"][2].fin,
            regime=centre["modele"].regime,
        )
    with CaptureQueriesContext(connection) as apres:
        client.get(reverse("core:accueil"))
    assert len(apres) <= len(avant) + 2, (len(avant), len(apres))  # pas de requête par agent ni par garde
