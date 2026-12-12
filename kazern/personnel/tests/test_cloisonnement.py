"""Régressions multicentres T12/T13 (A02/A03, RF-02)."""

from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from conftest import connecter
from kazern.comptes.models import Habilitation, Role
from kazern.personnel import selectors, services
from kazern.personnel.models import Aptitude, Document

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("fragment", [False, True])
def test_annuaire_coordonnees_par_agent(client, fabrique, org, fragment):
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    Habilitation.objects.create(utilisateur=chef, role=Role.AGENT, cis=org["b"])
    fabrique.agent(org["a"], telephone="0694112233")
    agent_b = fabrique.agent(org["b"], telephone="0694556677")
    fabrique.agent(org["b"], utilisateur=chef, telephone="0694889900")
    connecter(client, chef)
    options = {"HTTP_HX_REQUEST": "true"} if fragment else {}
    reponse = client.get(reverse("personnel:annuaire"), **options)
    assert reponse.status_code == 200
    assert agent_b.nom.upper().encode() in reponse.content
    assert b"0694112233" in reponse.content
    assert b"0694889900" in reponse.content
    assert b"0694556677" not in reponse.content


def test_coordonnees_fiche_et_pdf(client, fabrique, org, monkeypatch):
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    Habilitation.objects.create(utilisateur=chef, role=Role.AGENT, cis=org["b"])
    agent_a = fabrique.agent(org["a"], telephone="0694112233")
    agent_b = fabrique.agent(org["b"], telephone="0694556677")
    connecter(client, chef)

    # Capturer le HTML transmis au moteur PDF, sans dépendance au rendu natif.
    class PDF:
        def __init__(self, *, string):
            self.html = string

        def write_pdf(self):
            return self.html.encode()

    monkeypatch.setattr("weasyprint.HTML", PDF)
    for vue in ("fiche", "fiche_pdf"):
        for agent, visible in ((agent_a, True), (agent_b, False)):
            reponse = client.get(reverse(f"personnel:{vue}", args=[agent.uid]))
            assert reponse.status_code == 200
            assert (agent.telephone.encode() in reponse.content) == visible


def test_export_personnel_coordonnees_par_agent(client, fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    Habilitation.objects.create(utilisateur=rh, role=Role.ADMINISTRATEUR, cis=org["b"])
    fabrique.agent(org["a"], telephone="0694112233")
    fabrique.agent(org["b"], telephone="0694556677")
    connecter(client, rh)
    reponse = client.get(reverse("echanges:exporter", args=["personnel"]))
    assert reponse.status_code == 200
    classeur = load_workbook(BytesIO(reponse.content), read_only=True)
    valeurs = [v for ligne in classeur.active.values for v in ligne]
    classeur.close()
    assert "0694112233" in valeurs
    assert "0694556677" not in valeurs


def test_lecture_personnelle_ne_confere_pas_la_gestion(client, fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    agent = fabrique.agent(org["b"], utilisateur=rh, telephone="0694556677")
    connecter(client, rh)
    assert selectors.peut_voir_coordonnees(rh, agent)
    assert not selectors.peut_gerer(rh, agent)
    assert selectors.peut_gerer(rh, fabrique.agent(org["a"]))
    assert client.get(reverse("personnel:fiche", args=[agent.uid])).status_code == 200
    for vue in ("modifier", "deposer_document"):
        url = reverse(f"personnel:{vue}", args=[agent.uid])
        assert client.get(url).status_code == 403
        assert client.post(url, {}).status_code == 403
    for nature in ("affectation", "competence", "grade", "titre", "engagement", "seance"):
        url = reverse("personnel:ajouter", args=[agent.uid, nature])
        assert client.get(url).status_code == 403
        assert client.post(url, {}).status_code == 403
    assert client.get(reverse("personnel:ajouter", args=[agent.uid, "absence"])).status_code == 200
    with pytest.raises(PermissionError):
        services.enregistrer_agent(agent, rh)
    fichier = SimpleUploadedFile("test.pdf", b"%PDF-1.4 test", content_type="application/pdf")
    with pytest.raises(PermissionError):
        services.deposer_document(agent, rh, fichier, type="autre", titre="Test")
    assert not Document.objects.filter(agent=agent).exists()


def test_referent_aptitude_hors_cis_meme_pour_soi(client, fabrique, org):
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, cis=org["a"])
    agent = fabrique.agent(org["b"], utilisateur=referent)
    connecter(client, referent)
    url = reverse("personnel:aptitude", args=[agent.uid])
    assert client.get(url).status_code == 403
    assert client.post(url, {}).status_code == 403
    with pytest.raises(PermissionError):
        services.saisir_aptitude(agent, referent, statut="apte", decide_le=timezone.localdate())
    assert not Aptitude.objects.filter(agent=agent).exists()
    agent_a = fabrique.agent(org["a"])
    assert services.saisir_aptitude(agent_a, referent, statut="apte", decide_le=timezone.localdate()).pk


@pytest.mark.parametrize("decalage", [-1, 1])
def test_droit_coordonnees_exclut_affectation_non_courante(fabrique, org, decalage):
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent = fabrique.agent(org["a"])
    jour = timezone.localdate()
    if decalage < 0:
        agent.affectations.update(fin=jour - timedelta(days=1))
    else:
        agent.affectations.update(debut=jour + timedelta(days=1))
    assert not selectors.peut_voir_coordonnees(chef, agent)
    assert not selectors.peut_gerer(chef, agent)
    assert not selectors.annoter_droit_coordonnees(
        type(agent).objects.filter(pk=agent.pk), chef
    ).get().voir_coordonnees



def test_service_document_refuse_lecture_hors_perimetre(fabrique, org):
    rh_a = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    rh_b = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["b"])
    agent = fabrique.agent(org["b"])
    fichier = SimpleUploadedFile("test.pdf", b"%PDF-1.4 test", content_type="application/pdf")
    document = services.deposer_document(agent, rh_b, fichier, type="autre", titre="Test")
    with pytest.raises(PermissionError):
        services.lire_document(document, rh_a)
    assert services.lire_document(document, rh_b) == b"%PDF-1.4 test"
