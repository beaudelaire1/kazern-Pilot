"""P8 : tableau de bord aptitude du référent SSSM, seul à voir le détail médical."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.materiel.models import Engin, Fonction, PosteArmement, TypeEngin
from kazern.personnel import services as personnel
from kazern.rh import aptitude
from kazern.rh.models import VisiteMedicale

pytestmark = pytest.mark.django_db


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="Secours test")
    Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    PosteArmement.objects.create(type_engin=type_engin, libelle="Conducteur", fonction=Fonction.CONDUCTEUR)
    agents = [fabrique.agent(cis) for _ in range(4)]
    jour = timezone.localdate()
    personnel.saisir_aptitude(
        agents[0],
        referent,
        statut="apte_restrictions",
        decide_le=jour - timedelta(days=10),
        valide_jusqu_au=jour + timedelta(days=200),
        fonctions_interdites=["conducteur"],
    )
    personnel.saisir_aptitude(
        agents[1],
        referent,
        statut="inapte_temp",
        decide_le=jour - timedelta(days=5),
        valide_jusqu_au=jour + timedelta(days=25),
    )
    personnel.saisir_aptitude(
        agents[2],
        referent,
        statut="apte",
        decide_le=jour - timedelta(days=400),
        valide_jusqu_au=jour + timedelta(days=20),
    )
    # agents[3] : aucune décision, donc visite échue.
    VisiteMedicale.objects.create(
        agent=agents[2],
        cis=cis,
        rendez_vous=timezone.now() + timedelta(days=7),
        lieu="SSSM Cayenne",
        cree_par=referent,
    )
    return {"cis": cis, "referent": referent, "agents": agents, **org}


def test_synthese(centre):
    a = centre["agents"]
    s = aptitude.synthese(centre["cis"], a)
    assert [r.agent for r in s.restrictions] == [a[0]]
    assert s.restrictions[0].fonctions == ["conducteur"] and s.restrictions[0].postes == ["VSX — Conducteur"]
    assert [i.agent for i in s.inaptes_temporaires] == [a[1]] and s.inaptes_temporaires[0].etat == ("attente", "J-25")
    assert [x.agent for x in s.echues] == [a[3]]
    # La reprise après inaptitude temporaire est aussi une échéance à venir.
    assert [x.agent for x in s.a_venir] == [a[2], a[1]] and s.a_venir[0].planifiee is not None
    assert [v.agent for v in s.convocations] == [a[2]]  # rendez-vous sans convocation
    assert s.part_aptes == 50  # restriction et apte sur 4 agents
    assert len(s.historique) == 3
    repartition = dict(zip(s.repartition.categories, s.repartition.series[0].valeurs, strict=True))
    assert repartition["Inapte temporaire"] == 1 and repartition[aptitude.SANS_DECISION] == 1
    assert s.echeances.categories[0] == "Échues" and sum(sum(x.valeurs) for x in s.echeances.series) == 3


def test_ecran_du_referent_journalise(client, centre):
    connecter(client, centre["referent"])
    avant = EvenementAudit.objects.filter(action=EvenementAudit.Action.CONSULTATION).count()
    reponse = client.get(reverse("rh:aptitude"))
    assert reponse.status_code == 200
    html = reponse.content.decode()
    assert "Restrictions en cours" in html and "conducteur" in html and "VSX — Conducteur" in html
    assert "Inaptitudes temporaires" in html and "<svg" in html
    assert EvenementAudit.objects.filter(action=EvenementAudit.Action.CONSULTATION).count() == avant + 1
    accueil = client.get(reverse("core:accueil"))
    assert {t.libelle for t in accueil.context["tableau"].tuiles} >= {"Visites échues", "Restrictions en cours"}
    modules = {m.libelle for m in accueil.context["modules_navigation"]}
    assert "Aptitude SSSM" in modules
    assert client.get(reverse("rh:tableau")).url == reverse("rh:aptitude")


@pytest.mark.parametrize("role", [Role.GESTIONNAIRE_RH, Role.CHEF_CENTRE, Role.CHEF_GARDE, Role.AGENT])
def test_non_divulgation(client, centre, fabrique, role):
    """P8.2 : aucun autre profil n'ouvre le tableau ni ne voit les fonctions interdites."""
    autre = fabrique.utilisateur(role, cis=centre["cis"])
    connecter(client, autre)
    assert client.get(reverse("rh:aptitude")).status_code == 403
    modules = {m.libelle for m in client.get(reverse("core:accueil")).context["modules_navigation"]}
    assert "Aptitude SSSM" not in modules
    if role in (Role.GESTIONNAIRE_RH, Role.CHEF_CENTRE):
        visites = client.get(reverse("rh:visites") + "?vue=toutes").content.decode()
        assert "Apte avec restrictions" in visites  # la décision seule
        assert "conducteur" not in visites.lower()  # jamais la fonction interdite


def test_requetes_bornees(client, centre, fabrique):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    connecter(client, centre["referent"])
    client.get(reverse("rh:aptitude"))
    with CaptureQueriesContext(connection) as avant:
        client.get(reverse("rh:aptitude"))
    for _ in range(10):
        agent = fabrique.agent(centre["cis"])
        personnel.saisir_aptitude(
            agent,
            centre["referent"],
            statut="apte_restrictions",
            decide_le=timezone.localdate(),
            fonctions_interdites=["conducteur"],
        )
    with CaptureQueriesContext(connection) as apres:
        client.get(reverse("rh:aptitude"))
    assert len(apres) <= len(avant) + 1, (len(avant), len(apres))
