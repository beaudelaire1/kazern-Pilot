"""Import et export Excel : modèle, aperçu, validation ligne par ligne, comptes créés, exports."""

from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from conftest import MDP, connecter
from kazern.comptes.models import Habilitation, Role
from kazern.echanges import imports
from kazern.echanges.models import ImportExcel
from kazern.personnel.models import Agent

pytestmark = pytest.mark.django_db

ENTETES = ["Matricule", "Nom", "Prénom", "Statut", "Grade", "Caserne", "E-mail", "Téléphone", "Date d'entrée"]


def _classeur(lignes, entetes=ENTETES) -> SimpleUploadedFile:
    classeur = Workbook()
    feuille = classeur.active
    feuille.append(entetes)
    for ligne in lignes:
        feuille.append(ligne)
    sortie = BytesIO()
    classeur.save(sortie)
    return SimpleUploadedFile("personnel.xlsx", sortie.getvalue())


@pytest.fixture
def rh(org, fabrique, client):
    compte = fabrique.utilisateur(Role.GESTIONNAIRE_RH, sdis=org["sdis"])
    connecter(client, compte)
    return compte


def _importer(client, lignes, cle="personnel", entetes=ENTETES):
    reponse = client.post(reverse("echanges:deposer", args=[cle]), {"fichier": _classeur(lignes, entetes)})
    assert reponse.status_code == 302, reponse
    return ImportExcel.objects.latest("cree_le")


def test_identifiant_et_mot_de_passe(org):
    assert imports.identifiant("1234", org["a"]) == "sap1234a"

    class Mat:
        code = "MAT"

    assert imports.identifiant("00-42", Mat()) == "sap0042mat"
    mdp = imports.mot_de_passe_provisoire()
    assert len(mdp) == 14 and any(c.isupper() for c in mdp) and any(c.isdigit() for c in mdp)
    assert mdp != imports.mot_de_passe_provisoire()


def test_modele_telechargeable(client, rh):
    reponse = client.get(reverse("echanges:modele", args=["personnel"]))
    assert reponse.status_code == 200
    classeur = load_workbook(BytesIO(reponse.content))
    assert [c.value for c in classeur.active[1]] == ENTETES
    assert "Notice" in classeur.sheetnames


def test_import_personnel_apercu_puis_confirmation(client, rh, org, fabrique, django_capture_on_commit_callbacks):
    existant = fabrique.agent(org["a"], matricule="777", nom="ANCIEN", prenom="Paul")
    lignes = [
        ["1234", "Dupont", "Marie", "SPV", "SAP1", "A", "marie@exemple.fr", "0694 11 22 33", "01/09/2020"],
        ["777", "Ancien", "Paul", "SPP", "CPL", "A", "paul@exemple.fr", "", ""],
        ["1234", "Dupont", "Marie", "SPV", "", "A", "autre@exemple.fr", "", ""],  # doublon dans le fichier
        ["5555", "Sans", "Mail", "SPV", "", "A", "", "", ""],  # pas d'e-mail pour envoyer l'identifiant
        ["6666", "Hors", "Centre", "SPV", "", "ZZZ", "x@exemple.fr", "", ""],  # caserne inconnue
        ["8888", "Grade", "Faux", "SPV", "GENERAL", "A", "y@exemple.fr", "", ""],
        ["9999", "Date", "Fausse", "SPV", "", "A", "z@exemple.fr", "", "31/02/2020"],
    ]
    import_ = _importer(client, lignes)
    assert import_.etat == ImportExcel.Etat.ANALYSE
    assert (import_.bilan["crees"], import_.bilan["maj"], import_.bilan["rejets"]) == (1, 1, 5)
    motifs = {ligne["numero"]: " ".join(ligne["motifs"]) for ligne in import_.bilan["lignes"]}
    assert "double" in motifs[4] and "E-mail manquant" in motifs[5] and "ZZZ" in motifs[6]
    assert "GENERAL" in motifs[7] and "date illisible" in motifs[8]
    # Rien n'est écrit avant la confirmation.
    assert not Agent.objects.filter(matricule="1234").exists()
    page = client.get(reverse("echanges:apercu", args=[import_.uid])).content.decode()
    assert "Confirmer l'import" in page and "Rejetée" in page

    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("echanges:confirmer", args=[import_.uid]))
    import_.refresh_from_db()
    assert import_.etat == ImportExcel.Etat.APPLIQUE and import_.contenu is None
    marie = Agent.objects.get(matricule="1234")
    assert marie.nom == "DUPONT" and marie.grade.code == "SAP1" and marie.affectations.get().cis == org["a"]
    compte = marie.utilisateur
    assert compte.username == "sap1234a" and compte.doit_changer_mot_de_passe and compte.email == "marie@exemple.fr"
    assert Habilitation.objects.filter(utilisateur=compte, role=Role.AGENT, cis=org["a"]).exists()
    existant.refresh_from_db()
    assert existant.statut == "spp" and existant.utilisateur.username == "sap777a"
    # Un e-mail par compte créé, avec l'identifiant et le mot de passe provisoire.
    assert len(mail.outbox) == 2
    message = next(m for m in mail.outbox if m.to == ["marie@exemple.fr"])
    assert "sap1234a" in message.body and "Mot de passe provisoire" in message.body
    # Rejouer le même fichier : tout est en mise à jour, aucun doublon d'agent ni de compte.
    second = _importer(client, lignes[:2])
    assert (second.bilan["crees"], second.bilan["maj"]) == (0, 2)
    client.post(reverse("echanges:confirmer", args=[second.uid]))
    assert Agent.objects.filter(matricule="1234").count() == 1
    assert get_user_model().objects.filter(username="sap1234a").count() == 1


def test_mot_de_passe_force_a_la_premiere_connexion(client, rh, org, django_capture_on_commit_callbacks):
    import_ = _importer(client, [["4321", "Martin", "Lea", "SPV", "", "A", "lea@exemple.fr", "", ""]])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("echanges:confirmer", args=[import_.uid]))
    message = mail.outbox[-1].body
    provisoire = message.split("Mot de passe provisoire : ")[1].split()[0]
    client.logout()
    assert client.login(username="sap4321a", password=provisoire)
    # Toute page renvoie vers le changement de mot de passe.
    assert client.get(reverse("core:accueil")).url == reverse("comptes:changer_mot_de_passe")
    reponse = client.post(
        reverse("comptes:changer_mot_de_passe"),
        {"actuel": "mauvais", "mot_de_passe": MDP + "x", "confirmation": MDP + "x"},
    )
    assert reponse.status_code == 200 and "incorrect" in reponse.content.decode()
    reponse = client.post(
        reverse("comptes:changer_mot_de_passe"),
        {"actuel": provisoire, "mot_de_passe": MDP + "x", "confirmation": MDP + "x"},
    )
    assert reponse.status_code == 302
    compte = get_user_model().objects.get(username="sap4321a")
    assert not compte.doit_changer_mot_de_passe and compte.check_password(MDP + "x")
    assert client.get(reverse("core:accueil")).status_code == 200


def test_identifiant_deja_pris_rejete(client, rh, org, django_user_model):
    django_user_model.objects.create_user("sap1111a", password=MDP)
    import_ = _importer(client, [["1111", "Pris", "Deja", "SPV", "", "A", "p@exemple.fr", "", ""]])
    assert import_.bilan["rejets"] == 1 and "déjà pris" in import_.bilan["lignes"][0]["motifs"][0]


def test_fichier_illisible_ou_colonnes_manquantes(client, rh):
    reponse = client.post(
        reverse("echanges:deposer", args=["personnel"]),
        {"fichier": SimpleUploadedFile("x.xlsx", b"pas excel")},
        follow=True,
    )
    assert "pas un classeur Excel" in reponse.content.decode()
    reponse = client.post(
        reverse("echanges:deposer", args=["personnel"]),
        {"fichier": _classeur([["1"]], ["Matricule"])},
        follow=True,
    )
    assert "Colonnes obligatoires absentes" in reponse.content.decode()


def test_import_competences_et_articles(client, rh, org, fabrique):
    fabrique.agent(org["a"], matricule="1234")
    import_ = _importer(
        client,
        [["1234", "EQ_SAP", "01/01/2020", "01/06/2026"], ["1234", "INCONNUE", "01/01/2020", ""]],
        "competences",
        ["Matricule", "Code compétence", "Obtenue le", "Dernière validation"],
    )
    assert (import_.bilan["crees"], import_.bilan["rejets"]) == (1, 1)
    client.post(reverse("echanges:confirmer", args=[import_.uid]))
    assert Agent.objects.get(matricule="1234").competences.get().competence.code == "EQ_SAP"
    import_ = _importer(
        client,
        [["comp-10", "Compresses", "Consommable", "boîte", "oui", "non"]],
        "articles",
        ["Code", "Libellé", "Catégorie", "Unité", "Périssable", "Suivi par numéro de série"],
    )
    client.post(reverse("echanges:confirmer", args=[import_.uid]))
    from kazern.materiel.models import Article

    article = Article.objects.get(code="COMP-10")
    assert article.perissable and not article.serialise and article.unite == "boîte"


@pytest.mark.parametrize("cle", ["personnel", "competences", "aptitudes", "gardes", "interventions", "stocks"])
def test_exports(client, rh, org, fabrique, cle):
    fabrique.agent(org["a"], matricule="1234", nom="DUPONT")
    reponse = client.get(reverse("echanges:exporter", args=[cle]) + "?mois=2026-12")
    assert reponse.status_code == 200
    classeur = load_workbook(BytesIO(reponse.content))
    assert classeur.active.max_row >= 1
    if cle == "personnel":
        assert classeur.active["A2"].value == "1234"


def test_reserve_aux_rh_et_admin(client, org, fabrique):
    connecter(client, fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"]))
    assert client.get(reverse("echanges:index")).status_code == 403
    assert client.get(reverse("echanges:exporter", args=["personnel"])).status_code == 403



def test_import_personnel_ne_transfere_pas_un_agent_hors_perimetre(client, fabrique, org):
    rh_a = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    agent_b = fabrique.agent(org["b"], matricule="9876", nom="Initial")
    connecter(client, rh_a)
    import_ = _importer(client, [["9876", "Modifie", "Test", "SPV", "", "A", "test@exemple.fr", "", ""]])
    assert import_.bilan["rejets"] == 1
    client.post(reverse("echanges:confirmer", args=[import_.uid]))
    agent_b.refresh_from_db()
    assert agent_b.nom == "Initial"
    assert agent_b.affectations.get().cis_id == org["b"].pk


def test_import_personnel_ne_change_pas_les_affectations_historiques(client, rh, fabrique, org):
    agent = fabrique.agent(org["a"], matricule="9876", nom="Initial")
    affectation = agent.affectations.get()
    import_ = _importer(client, [["9876", "Modifie", "Test", "SPV", "", "B", "test@exemple.fr", "", ""]])
    assert import_.bilan["rejets"] == 1
    client.post(reverse("echanges:confirmer", args=[import_.uid]))
    affectation.refresh_from_db()
    assert affectation.principale and affectation.cis_id == org["a"].pk
