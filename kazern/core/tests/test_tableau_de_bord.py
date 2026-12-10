"""Tableau de bord et navigation propres à chaque profil."""

from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.core.temps import instant_local
from kazern.materiel import services as materiel
from kazern.materiel.models import Article, Emplacement, Engin, Mouvement, PosteArmement, TypeEngin
from kazern.planning.models import AffectationGarde, Creneau, ModeleCreneau, Planning
from kazern.verifications import services as verifs
from kazern.verifications.models import Periodicite, Planification

pytestmark = pytest.mark.django_db


def _structure(libelle):
    return {"sections": [{"id": "s", "titre": "S", "elements": [{"id": "e", "libelle": libelle, "type": "etat"}]}]}


@pytest.fixture
def centre(org, fabrique):
    """Un VSAV armé sur la garde en cours : chef d'agrès, conducteur, équipier."""
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    postes = {
        f: PosteArmement.objects.create(type_engin=type_engin, libelle=libelle, fonction=f, ordre=i)
        for i, (f, libelle) in enumerate(
            (("chef_agres", "Chef d'agrès"), ("conducteur", "Conducteur"), ("equipier", "Équipier"))
        )
    }
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis, first_name="Chef")
    for nom, fonction in (("VSX — partie conducteur", "conducteur"), ("VSX — cellule sanitaire", "equipier")):
        g = verifs.creer_gabarit(org["sdis"], nom, type_engin=type_engin, structure=_structure(nom), fonction=fonction)
        verifs.publier(g.brouillon(), chef)
        Planification.objects.create(gabarit=g, cis=cis, periodicite=Periodicite.PRISE_DE_GARDE, fonction=fonction)

    maintenant = timezone.localtime()
    jour = maintenant.date() if maintenant.time() >= time(7, 30) else maintenant.date() - timedelta(days=1)
    modele = ModeleCreneau.objects.create(cis=cis, libelle="24 h", code="24H", heure_debut=time(7, 30), duree_heures=24)
    planning = Planning.objects.create(cis=cis, mois=jour.replace(day=1), etat=Planning.Etat.PUBLIE)
    debut = instant_local(jour, time(7, 30))
    creneau = Creneau.objects.create(
        planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=24), regime=modele.regime
    )
    creneau.engins.add(engin)
    comptes = {}
    for fonction in postes:
        comptes[fonction] = fabrique.utilisateur(Role.AGENT, cis=cis)
        agent = fabrique.agent(cis, utilisateur=comptes[fonction])
        AffectationGarde.objects.create(
            creneau=creneau,
            engin=engin,
            poste=postes[fonction],
            agent=agent,
            debut=creneau.debut,
            fin=creneau.fin,
            regime=modele.regime,
        )
    verifs.planifier(jour, cis)

    materiel.creer_anomalie(cis, "Porte latérale dure", engin=engin)
    compresses = Article.objects.create(sdis=org["sdis"], code="CMP", libelle="Compresses", perissable=True)
    cellule = Emplacement.objects.create(cis=cis, engin=engin, libelle="Cellule")
    materiel.enregistrer_mouvement(
        nature=Mouvement.Nature.ENTREE,
        article=compresses,
        quantite=5,
        destination=cellule,
        peremption=timezone.localdate() + timedelta(days=10),
    )
    sans_garde = fabrique.utilisateur(Role.AGENT, cis=cis)
    fabrique.agent(cis, utilisateur=sans_garde)
    return {
        "cis": cis,
        "comptes": comptes,
        "chef": chef,
        "chef_garde": fabrique.utilisateur(Role.CHEF_GARDE, cis=cis),
        "materiel": fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=cis),
        "rh": fabrique.utilisateur(Role.GESTIONNAIRE_RH, sdis=org["sdis"]),
        "sans_garde": sans_garde,
    }


def _tableau(client, utilisateur):
    connecter(client, utilisateur)
    reponse = client.get(reverse("core:accueil"))
    assert reponse.status_code == 200
    tableau = reponse.context["tableau"]
    return tableau, [b.titre for b in tableau.blocs], [t.libelle for t in tableau.tuiles]


def test_conducteur(client, centre):
    tableau, blocs, _ = _tableau(client, centre["comptes"]["conducteur"])
    assert tableau.profil == "Conducteur" and "VSX 1" in tableau.sous_titre
    assert [ligne.texte for ligne in tableau.blocs[0].lignes] == ["VSX — partie conducteur"]
    assert "Anomalies du VSX 1" in blocs and "Péremptions du VSX 1" not in blocs
    assert "Mes prochaines gardes" in blocs


def test_equipier(client, centre):
    tableau, blocs, _ = _tableau(client, centre["comptes"]["equipier"])
    assert tableau.profil == "Équipier"
    assert [ligne.texte for ligne in tableau.blocs[0].lignes] == ["VSX — cellule sanitaire"]
    peremptions = next(b for b in tableau.blocs if b.titre == "Péremptions du VSX 1")
    assert [ligne.texte for ligne in peremptions.lignes] == ["Compresses"]
    assert "Anomalies du VSX 1" not in blocs


def test_chef_d_agres(client, centre):
    tableau, blocs, _ = _tableau(client, centre["comptes"]["chef_agres"])
    assert tableau.profil == "Chef d'agrès"
    parties = next(b for b in tableau.blocs if b.titre == "Toutes les parties du VSX 1")
    assert len(parties.lignes) == 2
    assert "Mes rapports d'intervention à rédiger" in blocs


def test_chef_de_garde(client, centre):
    tableau, blocs, tuiles = _tableau(client, centre["chef_garde"])
    assert tableau.profil == "Chef de garde"
    assert tuiles == [
        "Garde du jour",
        "Confirmations en attente",
        "Vérifications à faire",
        "Rapports à valider",
        "Statistiques",
    ]
    assert "Dernière passation" in blocs
    garde = tableau.tuiles[0]
    assert garde.valeur == 3


def test_chef_de_centre(client, centre):
    tableau, _, tuiles = _tableau(client, centre["chef"])
    assert tableau.profil == "Chef de centre / adjoint"
    kpis = [k["libelle"] for k in tableau.cockpit["kpis"]]
    assert kpis == [
        "POJ aujourd'hui",
        "Engins disponibles",
        "Alertes critiques",
        "Décisions en attente",
        "Interventions du mois",
        "Planning du mois",
    ]
    # P6.1 : pas de geste de terrain (ni garde du jour, ni taux de vérification).
    assert not {"Garde du jour", "Vérifications faites (7 j)"} & set(tuiles)


def test_referent_materiel(client, centre):
    tableau, blocs, tuiles = _tableau(client, centre["materiel"])
    assert tuiles == ["Anomalies ouvertes", "Péremptions à 30 jours", "Stocks sous le seuil"]
    assert tableau.tuiles[0].valeur == 1 and tableau.tuiles[1].valeur == 1
    assert "Anomalies ouvertes" in blocs


def test_gestionnaire_rh(client, centre):
    tableau, blocs, tuiles = _tableau(client, centre["rh"])
    assert tableau.profil == "Gestionnaire RH"
    assert tuiles == ["Échéances à 60 jours", "Statistiques"] and blocs == ["Échéances à venir"]


def test_agent_sans_garde(client, centre):
    tableau, blocs, tuiles = _tableau(client, centre["sans_garde"])
    assert tableau.sous_titre == "Pas de garde en ce moment"
    assert tuiles == [] and blocs == ["Mes prochaines gardes", "Mes obligations"]


@pytest.mark.parametrize(
    ("compte", "voit", "ne_voit_pas"),
    [
        (
            "sans_garde",
            {"Planning des gardes", "Engins et matériel"},
            {"Personnel", "Confirmations", "Registre et rapports", "Vérifications"},
        ),
        ("rh", {"Personnel", "Compétences et formation"}, {"Vérifications", "Engins et matériel", "Confirmations"}),
        ("materiel", {"Engins et matériel"}, {"Personnel", "Confirmations", "Registre et rapports", "Vérifications"}),
        # « Vérifications » n'est plus une entrée du volet : on y accède par « Engins et matériel ».
        # Chef de centre : menu de pilotage propre, sans entrée de terrain.
        (
            "chef",
            {"Pilotage", "Effectifs et POJ", "Registre et rapports à valider", "Personnel et RH"},
            {"Vérifications", "Planning des gardes", "Engins et matériel", "Tableau de bord"},
        ),
    ],
)
def test_navigation_filtree_par_profil(client, centre, compte, voit, ne_voit_pas):
    connecter(client, centre[compte])
    modules = {m.libelle for m in client.get(reverse("core:accueil")).context["modules_navigation"]}
    assert ("Pilotage" if compte == "chef" else "Tableau de bord") in modules
    assert voit <= modules
    assert not (ne_voit_pas & modules)
