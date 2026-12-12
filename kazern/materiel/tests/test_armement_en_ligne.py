"""Armement modifiable en ligne (P10.3) : quantité htmx, ordre par glisser-déposer, journal, accès depuis le parc."""

import pytest
from django.urls import reverse

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.materiel import arborescence as arbo
from kazern.materiel.models import Engin, MaterielAttendu, TypeEngin

pytestmark = pytest.mark.django_db


@pytest.fixture
def vsav(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    tiroir = arbo.ajouter_compartiment(type_engin, "Tiroir 1", chef)
    compresses = arbo.enregistrer_attendu(tiroir, {"libelle": "Compresses stériles", "quantite": "25"}, chef)
    gants = arbo.enregistrer_attendu(tiroir, {"libelle": "Gants nitrile", "quantite": "10"}, chef)
    return {"type": type_engin, "chef": chef, "tiroir": tiroir, "compresses": compresses, "gants": gants, **org}


def _url(vsav):
    return reverse("materiel:arborescence_action", args=["type", vsav["type"].pk])


def test_passer_les_compresses_de_25_a_30_en_ligne(client, vsav):
    connecter(client, vsav["chef"])
    page = client.get(reverse("materiel:arborescence", args=["type", vsav["type"].pk]))
    assert 'name="quantite"' in page.text and 'hx-post="' in page.text and "js/arborescence.js" in page.text
    reponse = client.post(
        _url(vsav), {"action": "quantite", "attendu": vsav["compresses"].pk, "quantite": "30"}, HTTP_HX_REQUEST="true"
    )
    assert reponse.status_code == 200
    assert 'value="30"' in reponse.text and "Enregistré" in reponse.text
    vsav["compresses"].refresh_from_db()
    assert vsav["compresses"].quantite == 30
    evenement = EvenementAudit.objects.filter(objet_type="materiel.materielattendu").latest("horodatage")
    assert evenement.avant == {"quantite": 25} and evenement.apres["quantite"] == 30
    journal = arbo.journal(vsav["type"])
    assert journal[0]["quoi"] == "Quantité 25 → 30" and "Compresses stériles" in journal[0]["objet"]
    page = client.get(reverse("materiel:arborescence", args=["type", vsav["type"].pk]))
    assert "Quantité 25 → 30" in page.text


def test_quantite_invalide_signalee_sans_rien_changer(client, vsav):
    connecter(client, vsav["chef"])
    reponse = client.post(
        _url(vsav), {"action": "quantite", "attendu": vsav["compresses"].pk, "quantite": "-3"}, HTTP_HX_REQUEST="true"
    )
    assert reponse.status_code == 422 and 'aria-invalid="true"' in reponse.text
    vsav["compresses"].refresh_from_db()
    assert vsav["compresses"].quantite == 25


def test_quantite_sans_htmx_redirige(client, vsav):
    connecter(client, vsav["chef"])
    reponse = client.post(_url(vsav), {"action": "quantite", "attendu": vsav["compresses"].pk, "quantite": "0"})
    assert reponse.status_code == 302
    vsav["compresses"].refresh_from_db()
    assert vsav["compresses"].quantite == 0


def test_ordre_par_glisser_deposer(client, vsav):
    connecter(client, vsav["chef"])
    ordre = [vsav["gants"].pk, vsav["compresses"].pk]
    reponse = client.post(
        _url(vsav), {"action": "ordonner", "compartiment": vsav["tiroir"].pk, "ordre": ordre}, HTTP_HX_REQUEST="true"
    )
    assert reponse.status_code == 204
    assert (
        list(MaterielAttendu.objects.filter(compartiment=vsav["tiroir"]).order_by("ordre").values_list("pk", flat=True))
        == ordre
    )
    incomplet = client.post(
        _url(vsav),
        {"action": "ordonner", "compartiment": vsav["tiroir"].pk, "ordre": [vsav["gants"].pk]},
        HTTP_HX_REQUEST="true",
    )
    assert incomplet.status_code == 422


def test_un_agent_ne_modifie_pas_la_quantite(client, vsav, fabrique):
    agent = fabrique.utilisateur(Role.AGENT, cis=vsav["a"])
    connecter(client, agent)
    reponse = client.post(_url(vsav), {"action": "quantite", "attendu": vsav["compresses"].pk, "quantite": "30"})
    assert reponse.status_code == 403
    vsav["compresses"].refresh_from_db()
    assert vsav["compresses"].quantite == 25


def test_acces_a_l_armement_type_depuis_le_parc(client, vsav, fabrique):
    connecter(client, vsav["chef"])
    page = client.get(reverse("materiel:parc") + f"?cis={vsav['a'].pk}")
    assert reverse("materiel:arborescence", args=["type", vsav["type"].pk]) in page.text
    agent = fabrique.utilisateur(Role.AGENT, cis=vsav["a"])
    connecter(client, agent)
    page = client.get(reverse("materiel:parc") + f"?cis={vsav['a'].pk}")
    assert "Armement par type" not in page.text
