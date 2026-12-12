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
    kpi = next(k for k in tableau.cockpit["kpis"] if k["libelle"] == "POJ aujourd'hui")
    assert (kpi["valeur"], kpi["unite"]) == (1, "/1 types tenus") and "13 postes manquants sur 8 jours" in kpi["detail"]
    # Frise par type d'engin (P10.2) : une colonne FPX, le détail par garde au survol.
    assert [code for code, _ in tableau.cockpit["frise_types"]] == ["FPX"]
    demain = tableau.cockpit["frise"][1].cases[0]
    assert (demain.etat, demain.texte) == ("alerte", "−1") and ": 1/2" in demain.detail
    assert 'class="case-poj case-poj--alerte' in html and ": 1/2" in html


def test_alertes_decisions_rh_et_actions(client, centre):
    """Un engin indisponible et une anomalie critique ne figurent que comme alertes ; pas de taux de vérification."""
    Anomalie.objects.create(
        cis=centre["cis"], engin=centre["fpt"], titre="Fuite hydraulique", priorite=Anomalie.Priorite.CRITIQUE
    )
    tableau, html = _tableau(client, centre["chef"])
    assert [b.titre for b in tableau.blocs] == ["Ressources humaines"]
    assert "Vérifications faites" not in html  # pas de taux de vérification sur le poste de pilotage
    alertes = tableau.cockpit["alertes"]
    # Triées par gravité : l'anomalie critique d'abord, l'engin ensuite.
    assert alertes[0]["titre"] == "Fuite hydraulique" and alertes[0]["gravite"] == "critique"
    assert any(a["titre"].startswith("VSX 1 ") and a["gravite"] == "haute" for a in alertes)
    kpis = {k["libelle"]: k for k in tableau.cockpit["kpis"]}
    assert kpis["Alertes critiques"]["valeur"] == 1
    assert kpis["Engins disponibles"]["ton"] == "alerte"
    assert reverse("statistiques:index") in html  # P6.3 : accès direct
    assert {a.libelle for a in tableau.actions} >= {"Statistiques", "POJ", "Désigner un chef", "Qui est qui"}


def test_actions_rapides_en_grille_de_cartes(client, centre):
    _, html = _tableau(client, centre["chef"])
    assert 'class="actions-rapides-liste' in html
    assert '<strong class="action-rapide-titre">Qui est qui</strong>' in html
    assert '<span class="action-rapide-aide">Organigramme et contacts</span>' in html


def test_decisions_a_prendre_documents_a_signer(client, centre):
    from kazern.documents import services as documents
    from kazern.documents.models import DocumentCIS

    redacteur = centre["chef"]
    document = DocumentCIS(
        cis=centre["cis"],
        type="note_service",
        objet="Tenue des remises",
        corps="Texte.",
        date_document=timezone.localdate(),
    )
    document = documents.enregistrer_brouillon(document, redacteur)
    documents.soumettre(document, redacteur)
    tableau, html = _tableau(client, centre["chef"])
    decision = next(d for d in tableau.cockpit["decisions"] if d.categorie == "Document")
    assert decision.titre == "Tenue des remises" and tableau.cockpit["decisions_total"] >= 1
    assert "Tenue des remises" in html and reverse("documents:index") in html


def test_bloc_rh_visites_echues(client, centre):
    from datetime import date

    from kazern.personnel.models import Aptitude

    agent = centre["agents"][0]
    Aptitude.objects.create(
        agent=agent,
        statut="apte",
        decide_le=date(2020, 1, 1),
        valide_jusqu_au=date(2021, 1, 1),
        saisi_par=centre["chef"],
    )
    tableau, _ = _tableau(client, centre["chef"])
    rh = next(b for b in tableau.blocs if b.titre == "Ressources humaines")
    assert any("échue" in ligne.texte and agent.nom.upper() in ligne.detail for ligne in rh.lignes)


def test_menu_de_pilotage_sans_terrain(client, centre):
    tableau, html = _tableau(client, centre["chef"])
    connecter(client, centre["chef"])
    modules = [m.libelle for m in client.get(reverse("core:accueil")).context["modules_navigation"]]
    assert modules == [
        "Pilotage",
        "Effectifs et POJ",
        "Engins",
        "Registre et rapports à valider",
        "Personnel et RH",
        "Documents",
        "Statistiques",
        "Paramétrage",
    ]
    for interdit in (
        reverse("verifications:a_faire"),
        reverse("planning:mes_gardes"),
        reverse("planning:disponibilites"),
    ):
        assert f'href="{interdit}' not in html, interdit
    planning = client.get(reverse("planning:calendrier")).content.decode()
    assert "Mes gardes" not in planning
    # Pas de saisie personnelle pour le chef de centre, mais la vue des disponibilités du centre (12/12).
    assert f'href="{reverse("planning:disponibilites")}"' not in planning
    assert "Disponibilités du centre" in planning
    parc = client.get(reverse("materiel:parc")).content.decode()
    assert "Faire une vérification" not in parc and "Vérifications du jour" not in parc
    engin = client.get(reverse("materiel:engin", args=[centre["fpt"].pk])).content.decode()
    assert "Vérifier l'engin" not in engin and "apres-intervention" not in engin


def test_le_chef_n_accede_pas_aux_verifications(client, centre):
    connecter(client, centre["chef"])
    for url in (
        reverse("verifications:a_faire"),
        reverse("verifications:choisir_engin"),
        reverse("verifications:suivi"),
        reverse("verifications:gabarits"),
        reverse("verifications:engin", args=[centre["fpt"].pk]),
    ):
        assert client.get(url).status_code == 403, url
    assert client.post(reverse("verifications:apres_intervention", args=[centre["fpt"].pk])).status_code == 403


def test_chef_aussi_referent_materiel_garde_les_verifications(client, centre):
    from kazern.comptes.models import Habilitation

    Habilitation.objects.create(utilisateur=centre["chef"], role=Role.REFERENT_MATERIEL, cis=centre["cis"])
    connecter(client, centre["chef"])
    assert client.get(reverse("verifications:gabarits")).status_code == 200


def test_un_agent_garde_ses_gestes_de_terrain(client, centre, fabrique):
    agent = fabrique.utilisateur(Role.CHEF_GARDE, cis=centre["cis"])
    connecter(client, agent)
    assert client.get(reverse("verifications:a_faire")).status_code == 200
    modules = [m.libelle for m in client.get(reverse("core:accueil")).context["modules_navigation"]]
    assert "Pilotage" not in modules and "Engins et matériel" in modules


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


def test_decision_directe_depuis_le_cockpit(client, centre):
    """Un échange accepté se valide depuis le cockpit et l'on y revient ; la modale maison le demande."""
    from kazern.planning.models import Echange

    creneau = centre["creneaux"][2]
    demandeur, remplacant = centre["agents"][:2]
    affectation = AffectationGarde.objects.create(
        creneau=creneau, agent=demandeur, debut=creneau.debut, fin=creneau.fin, regime=creneau.regime
    )
    echange = Echange.objects.create(
        affectation=affectation, demandeur=demandeur, remplacant=remplacant, etat=Echange.Etat.ACCEPTE
    )
    tableau, html = _tableau(client, centre["chef"])
    decision = next(d for d in tableau.cockpit["decisions"] if d.categorie == "Garde")
    assert [a.libelle for a in decision.actions] == ["Valider", "Refuser"]
    assert reverse("planning:valider_echange", args=[echange.pk]) in html and "data-confirmer=" in html
    reponse = client.post(
        reverse("planning:valider_echange", args=[echange.pk]), {"decision": "refuser", "suivant": "/"}
    )
    assert reponse["Location"] == "/"
    echange.refresh_from_db()
    assert echange.etat == Echange.Etat.REFUSE
    # Un « suivant » hors du site est ignoré.
    reponse = client.post(
        reverse("planning:valider_echange", args=[echange.pk]), {"suivant": "https://exemple.invalid/"}
    )
    assert reponse["Location"] == reverse("planning:echanges")


def test_composants_du_systeme_de_design(client, centre):
    from kazern.core.templatetags.kazern import sparkline

    svg = sparkline([1, 3, 2])
    assert svg.startswith('<svg class="sparkline"') and "style=" not in svg  # CSP : pas de style en ligne
    assert sparkline([4]) == ""
    _, html = _tableau(client, centre["chef"])
    assert 'id="modale-confirmation"' in html and 'class="grille-kpi"' in html
    assert 'data-confirmer-titre="Se déconnecter ?"' in html  # déconnexion confirmée par la modale maison
