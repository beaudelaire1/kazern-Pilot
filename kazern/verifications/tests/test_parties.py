"""Vérification par poste : chaque partie d'un engin revient au poste qui la tient sur la garde."""

from datetime import date, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.core.temps import instant_local
from kazern.materiel.models import Engin, PosteArmement, TypeEngin
from kazern.personnel.models import Aptitude
from kazern.planning.models import AffectationGarde, Creneau, ModeleCreneau, Planning
from kazern.verifications import services
from kazern.verifications.models import Fiche, Periodicite, Planification

pytestmark = pytest.mark.django_db


def _structure(libelle):
    return {"sections": [{"id": "s", "titre": "S", "elements": [{"id": "e", "libelle": libelle, "type": "etat"}]}]}


@pytest.fixture
def garde(org, fabrique):
    """Un VSAV avec ses deux parties (conducteur, cellule) et une garde en cours armée par deux agents."""
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    postes = {
        f: PosteArmement.objects.create(type_engin=type_engin, libelle=f, fonction=f, ordre=i)
        for i, f in enumerate(("chef_agres", "conducteur", "equipier"))
    }
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    parties = {}
    for nom, fonction in (("VSX — partie conducteur", "conducteur"), ("VSX — cellule sanitaire", "equipier")):
        g = services.creer_gabarit(
            org["sdis"], nom, type_engin=type_engin, structure=_structure(nom), fonction=fonction
        )
        services.publier(g.brouillon(), chef)
        Planification.objects.create(gabarit=g, cis=cis, periodicite=Periodicite.PRISE_DE_GARDE, fonction=fonction)
        parties[fonction] = g

    maintenant = timezone.localtime()
    jour = maintenant.date() if maintenant.time() >= time(7, 30) else maintenant.date() - timedelta(days=1)
    modele = ModeleCreneau.objects.create(cis=cis, libelle="24 h", code="24H", heure_debut=time(7, 30), duree_heures=24)
    planning = Planning.objects.create(cis=cis, mois=jour.replace(day=1), etat=Planning.Etat.PUBLIE)
    debut = instant_local(jour, time(7, 30))
    creneau = Creneau.objects.create(
        planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=24), regime=modele.regime
    )
    creneau.engins.add(engin)
    comptes, agents = {}, {}
    for fonction in ("chef_agres", "conducteur", "equipier"):
        comptes[fonction] = fabrique.utilisateur(Role.AGENT, cis=cis)
        agents[fonction] = fabrique.agent(cis, utilisateur=comptes[fonction])
        Aptitude.objects.create(agent=agents[fonction], statut="apte", decide_le=date(2024, 1, 1), saisi_par=chef)
        AffectationGarde.objects.create(
            creneau=creneau,
            engin=engin,
            poste=postes[fonction],
            agent=agents[fonction],
            debut=creneau.debut,
            fin=creneau.fin,
            regime=modele.regime,
        )
    services.planifier(jour, cis)
    fiches = {f: Fiche.objects.get(version__gabarit=g) for f, g in parties.items()}
    return {
        "cis": cis,
        "engin": engin,
        "creneau": creneau,
        "postes": postes,
        "comptes": comptes,
        "agents": agents,
        "fiches": fiches,
        "parties": parties,
        "chef_garde": fabrique.utilisateur(Role.CHEF_GARDE, cis=cis),
        "fabrique": fabrique,
    }


def test_chaque_partie_est_assignee_au_poste_de_la_feuille_de_garde(garde):
    assert garde["fiches"]["conducteur"].assignee_a == garde["agents"]["conducteur"]
    assert garde["fiches"]["equipier"].assignee_a == garde["agents"]["equipier"]
    assert garde["fiches"]["conducteur"].poste_libelle == "Conducteur"
    assert garde["fiches"]["equipier"].poste_libelle == "Équipier"


def test_le_conducteur_voit_sa_partie_en_premier_et_pas_la_cellule(client, garde):
    connecter(client, garde["comptes"]["conducteur"])
    reponse = client.get(reverse("verifications:a_faire") + f"?cis={garde['cis'].pk}")
    assert reponse.status_code == 200
    assert [f.pk for f in reponse.context["mes_fiches"]] == [garde["fiches"]["conducteur"].pk]
    assert reponse.context["avancement"] == []
    page = reponse.content.decode()
    assert page.index("VSX — partie conducteur") < page.index("VSX — cellule sanitaire")


def test_l_equipier_voit_la_cellule(client, garde):
    connecter(client, garde["comptes"]["equipier"])
    reponse = client.get(reverse("verifications:a_faire") + f"?cis={garde['cis'].pk}")
    assert [f.pk for f in reponse.context["mes_fiches"]] == [garde["fiches"]["equipier"].pk]


def test_droits_de_saisie_par_poste(client, garde):
    # Sur ce type d'engin, les postes n'exigent aucune compétence : tout agent de garde apte peut vérifier.
    connecter(client, garde["comptes"]["conducteur"])
    assert client.get(reverse("verifications:saisie", args=[garde["fiches"]["conducteur"].uid])).status_code == 200
    assert client.get(reverse("verifications:saisie", args=[garde["fiches"]["equipier"].uid])).status_code == 200
    # Un chef d'agrès qui n'est pas de garde voit la fiche en lecture seule, avec le motif.
    chef_agres = garde["fabrique"].utilisateur(Role.CHEF_AGRES, cis=garde["cis"])
    connecter(client, chef_agres)
    url = reverse("verifications:saisie", args=[garde["fiches"]["equipier"].uid])
    reponse = client.get(url, follow=True)
    assert reponse.redirect_chain[-1][0] == reverse("verifications:fiche", args=[garde["fiches"]["equipier"].uid])
    assert "lecture seule" in reponse.content.decode()


def test_un_echange_de_poste_apres_creation_suit_la_feuille_de_garde(client, garde):
    # Le conducteur et l'équipier échangent leurs postes après la création des fiches.
    a = AffectationGarde.objects.get(agent=garde["agents"]["conducteur"])
    b = AffectationGarde.objects.get(agent=garde["agents"]["equipier"])
    b.delete()
    a.poste = garde["postes"]["equipier"]
    a.save(update_fields=["poste"])
    b.pk, b.poste = None, garde["postes"]["conducteur"]
    b.save()
    connecter(client, garde["comptes"]["conducteur"])
    assert client.get(reverse("verifications:saisie", args=[garde["fiches"]["equipier"].uid])).status_code == 200
    reponse = client.get(reverse("verifications:a_faire") + f"?cis={garde['cis'].pk}")
    assert [f.pk for f in reponse.context["mes_fiches"]] == [garde["fiches"]["equipier"].pk]
    garde["fiches"]["equipier"].refresh_from_db()
    assert garde["fiches"]["equipier"].assignee_a == garde["agents"]["conducteur"]


@pytest.mark.parametrize("compte", ["chef_garde", "chef_agres"])
def test_chefs_suivent_l_avancement_partie_par_partie(client, garde, compte):
    utilisateur = garde["chef_garde"] if compte == "chef_garde" else garde["comptes"]["chef_agres"]
    connecter(client, utilisateur)
    reponse = client.get(reverse("verifications:a_faire") + f"?cis={garde['cis'].pk}")
    avancement = reponse.context["avancement"]
    assert len(avancement) == 1 and avancement[0]["engin"] == garde["engin"]
    assert avancement[0]["total"] == 2 and avancement[0]["faites"] == 0
    assert "Avancement par engin" in reponse.content.decode()


def test_le_qr_de_l_engin_ouvre_la_partie_du_poste(client, garde):
    connecter(client, garde["comptes"]["equipier"])
    reponse = client.get(reverse("verifications:engin", args=[garde["engin"].pk]))
    assert reponse.status_code == 200
    assert reponse.context["fiche"] == garde["fiches"]["equipier"]


def test_planification_reprend_le_poste_de_la_partie(garde):
    from kazern.verifications.forms import FormulairePlanification

    formulaire = FormulairePlanification(gabarit=garde["parties"]["equipier"], cis=garde["cis"])
    assert formulaire.fields["fonction"].initial == "equipier"
