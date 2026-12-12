"""Armement type (fiches d'armement réelles) : import idempotent, fiches générées, surcharge par engin, différentiel."""

import json
from io import StringIO

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.materiel import arborescence as arbo
from kazern.materiel import armement
from kazern.materiel.models import Compartiment, Engin, MaterielAttendu, PartieArmement, TypeEngin
from kazern.verifications.models import Gabarit

MINI = {
    "types": [
        {
            "type": "VSAV",
            "fiche": "Fiche VSAV",
            "parties": {
                "conducteur": [
                    {
                        "emplacement": "Cabine",
                        "articles": [{"quantite": 1, "designation": "Radio portative"}],
                        "controles": ["Feux de détresse", "Niveau d'huile"],
                    }
                ],
                "equipier": [
                    {
                        "emplacement": "Cellule sanitaire",
                        "articles": [{"quantite": 2, "designation": "Bouteille O2"}],
                        "contenants": [
                            {
                                "emplacement": "Sac PS",
                                "couleur": "rouge",
                                "articles": [
                                    {"quantite": 25, "designation": "Compresses"},
                                    {"quantite": 0, "designation": "Attelle cuisse"},
                                ],
                            }
                        ],
                    }
                ],
            },
        },
        {
            "type": "CCFM",
            "parties": {
                "conducteur": [],
                "equipier": [{"emplacement": "Coffre AR", "articles": [{"quantite": 4, "designation": "Tuyau 45"}]}],
            },
        },
        {
            "type": "VID",
            "parties": {"equipier": [{"emplacement": "Coffre", "articles": [{"quantite": 1, "designation": "Pince"}]}]},
        },
    ]
}


@pytest.fixture
def parc(org, fabrique):
    sdis = org["sdis"]
    vsav = TypeEngin.objects.get_or_create(sdis=sdis, code="VSAV", defaults={"libelle": "VSAV"})[0]
    ccf = TypeEngin.objects.get_or_create(sdis=sdis, code="CCF", defaults={"libelle": "CCF"})[0]
    TypeEngin.objects.filter(sdis=sdis, code__in=["FPT", "VID", "FPT SR", "VSAV HR"]).delete()
    e1 = Engin.objects.create(cis=org["a"], type=vsav, indicatif="VSAV 1")
    e2 = Engin.objects.create(cis=org["a"], type=vsav, indicatif="VSAV 2")
    referent = fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=org["a"])
    return {"vsav": vsav, "ccf": ccf, "e1": e1, "e2": e2, "referent": referent, **org}


def _compte():
    return Compartiment.objects.count(), MaterielAttendu.objects.count()


# --- Import -------------------------------------------------------------------------------------------


def test_import_idempotent_et_rattachements(parc):
    bilan = armement.importer(parc["sdis"], MINI)
    assert bilan.types_crees == ["VID"] and bilan.rattachements == {"CCFM": "CCF"}
    assert (bilan.emplacements, bilan.lignes) == (5, 8)
    avant = _compte()
    second = armement.importer(parc["sdis"], MINI)
    assert (second.emplacements, second.lignes, second.types_crees) == (0, 0, [])
    assert _compte() == avant
    sac = Compartiment.objects.get(libelle="Sac PS")
    assert (sac.parent.libelle, sac.partie, sac.couleur) == ("Cellule sanitaire", PartieArmement.EQUIPIER, "rouge")
    cabine = Compartiment.objects.get(libelle="Cabine")
    assert cabine.partie == PartieArmement.CONDUCTEUR
    natures = dict(cabine.attendus.values_list("libelle", "nature"))
    assert natures == {"Radio portative": "materiel", "Feux de détresse": "controle", "Niveau d'huile": "controle"}
    assert Compartiment.objects.filter(type_engin=parc["ccf"], libelle="Coffre AR").exists()


def test_import_ne_touche_pas_aux_corrections(parc):
    armement.importer(parc["sdis"], MINI)
    o2 = MaterielAttendu.objects.get(libelle="Bouteille O2")
    arbo.enregistrer_attendu(o2.compartiment, {"libelle": "Bouteille O2", "quantite": "3"}, parc["referent"], o2)
    armement.importer(parc["sdis"], MINI)
    o2.refresh_from_db()
    assert o2.quantite == 3


def test_fichier_reel_matoury_se_charge(parc):
    donnees = armement.lire_fichier()
    codes = {t["type"] for t in donnees["types"]}
    assert codes == {"VSAV", "VSAV HR", "FPT SR", "CCFM", "VID"}
    bilan = armement.importer(parc["sdis"], donnees)
    assert bilan.emplacements > 50 and bilan.lignes > 300
    assert set(bilan.rattachements) == {"CCFM"}  # pas de type FPT dans cette fixture : FPT SR est créé
    assert armement.importer(parc["sdis"], donnees).lignes == 0


def test_commande(parc, tmp_path):
    fichier = tmp_path / "armement.json"
    fichier.write_text(json.dumps(MINI), encoding="utf-8")
    sortie = StringIO()
    call_command("charger_armement_type", fichier=str(fichier), sdis=parc["sdis"].code, generer=True, stdout=sortie)
    texte = sortie.getvalue()
    assert "5 emplacement(s) et 8 ligne(s)" in texte and "CCFM rattachée à CCF" in texte
    assert Gabarit.objects.filter(nom="Conducteur — VSAV", fonction="conducteur").exists()
    assert Gabarit.objects.filter(nom="Matériel — VSAV", fonction="equipier").exists()
    call_command("charger_armement_type", fichier=str(fichier), sdis=parc["sdis"].code, stdout=StringIO())
    assert Compartiment.objects.filter(libelle="Cabine").count() == 1


def test_commande_fichier_invalide(parc, tmp_path):
    fichier = tmp_path / "x.json"
    fichier.write_text("{}", encoding="utf-8")
    with pytest.raises(Exception, match="Import impossible"):
        call_command("charger_armement_type", fichier=str(fichier), sdis=parc["sdis"].code, stdout=StringIO())


# --- Fiches conducteur et équipier ----------------------------------------------------------------------


def test_fiches_conducteur_et_equipier(parc):
    armement.importer(parc["sdis"], MINI)
    conducteur = arbo.structure_depuis_arbre(parc["vsav"], PartieArmement.CONDUCTEUR)
    assert [s["titre"] for s in conducteur["sections"]] == ["Cabine"]
    elements = conducteur["sections"][0]["elements"]
    assert [(e["type"], e["libelle"]) for e in elements] == [
        ("quantite", "Radio portative"),
        ("etat", "Feux de détresse"),
        ("etat", "Niveau d'huile"),
    ]
    equipier = arbo.structure_depuis_arbre(parc["vsav"], PartieArmement.EQUIPIER)
    titres = [s["titre"] for s in equipier["sections"]]
    assert titres == ["Cellule sanitaire", "Cellule sanitaire › Sac PS (rouge)"]
    libelles = [e["libelle"] for s in equipier["sections"] for e in s["elements"]]
    assert "Attelle cuisse" not in libelles  # quantité 0 : non doté, hors fiche
    versions = arbo.generer_fiches(parc["vsav"], parc["referent"])
    assert [(v.gabarit.nom, v.gabarit.fonction) for v in versions] == [
        ("Conducteur — VSAV", "conducteur"),
        ("Matériel — VSAV", "equipier"),
    ]


def test_controle_sans_quantite_ni_seuil(parc):
    cabine = arbo.ajouter_compartiment(parc["vsav"], "Cabine", parc["referent"], partie=PartieArmement.CONDUCTEUR)
    c = arbo.enregistrer_attendu(
        cabine, {"nature": "controle", "libelle": "Pneus", "quantite": "5", "pression_min": "3"}, parc["referent"]
    )
    assert (c.quantite, c.pression_min, c.peremption) == (1, None, False)
    with pytest.raises(ValidationError, match="Nature"):
        arbo.enregistrer_attendu(cabine, {"nature": "x", "libelle": "Y"}, parc["referent"])


def test_partie_suit_le_parent(parc):
    r = parc["referent"]
    cabine = arbo.ajouter_compartiment(parc["vsav"], "Cabine", r, partie=PartieArmement.CONDUCTEUR)
    boite = arbo.ajouter_compartiment(parc["vsav"], "Boîte à gants", r, parent=cabine, partie=PartieArmement.EQUIPIER)
    assert boite.partie == PartieArmement.CONDUCTEUR
    arbo.changer_partie(cabine, PartieArmement.EQUIPIER, r)
    boite.refresh_from_db()
    assert boite.partie == PartieArmement.EQUIPIER
    with pytest.raises(ValidationError, match="principal"):
        arbo.changer_partie(boite, PartieArmement.CONDUCTEUR, r)


# --- Surcharge par engin et application ------------------------------------------------------------------


def test_engin_suit_le_type_par_defaut(parc):
    armement.importer(parc["sdis"], MINI)
    assert not armement.a_une_surcharge(parc["e1"])
    assert arbo.arborescence_effective(parc["e1"]) == parc["vsav"]
    d = armement.differentiel(parc["vsav"], parc["e1"])
    assert not d.surcharge and not d.a_appliquer


def test_surcharge_puis_differentiel_et_application(parc):
    r = parc["referent"]
    armement.importer(parc["sdis"], MINI)
    assert armement.personnaliser(parc["e1"], r) == 3
    with pytest.raises(ValidationError, match="déjà"):
        armement.personnaliser(parc["e1"], r)
    sac_engin = Compartiment.objects.get(engin=parc["e1"], libelle="Sac PS")
    assert sac_engin.origine.type_engin == parc["vsav"] and sac_engin.parent.engin == parc["e1"]
    # Adaptation propre à l'engin : gardée lors de l'application.
    propre = arbo.enregistrer_attendu(sac_engin, {"libelle": "Lampe frontale"}, r)
    # Le type évolue : un ajout, une quantité changée, un retrait.
    sac_type = Compartiment.objects.get(type_engin=parc["vsav"], libelle="Sac PS")
    arbo.enregistrer_attendu(sac_type, {"libelle": "Garrot", "quantite": "2"}, r)
    compresses = MaterielAttendu.objects.get(compartiment=sac_type, libelle="Compresses")
    arbo.enregistrer_attendu(sac_type, {"libelle": "Compresses", "quantite": "30"}, r, compresses)
    arbo.archiver_attendu(MaterielAttendu.objects.get(compartiment__type_engin=parc["vsav"], libelle="Bouteille O2"), r)

    d = armement.differentiel(parc["vsav"], parc["e1"])
    assert d.a_appliquer
    assert sorted((c.genre, c.libelle) for c in d.changements) == [
        ("ajout", "Garrot"),
        ("modification", "Compresses"),
        ("retrait", "Bouteille O2"),
    ]
    assert d.resume == "1 ajout · 1 modification · 1 retrait"
    assert armement.appliquer(parc["vsav"], parc["e1"], r) == 3
    lignes = dict(
        MaterielAttendu.objects.filter(compartiment__engin=parc["e1"], actif=True).values_list("libelle", "quantite")
    )
    assert lignes["Garrot"] == 2 and lignes["Compresses"] == 30 and "Bouteille O2" not in lignes
    assert "Lampe frontale" in lignes and MaterielAttendu.objects.get(pk=propre.pk).actif
    assert not armement.differentiel(parc["vsav"], parc["e1"]).changements
    assert armement.appliquer(parc["vsav"], parc["e1"], r) == 0  # rejouable
    assert EvenementAudit.objects.filter(objet_type="materiel.engin", objet_id=str(parc["e1"].pk)).count() >= 2


def test_appliquer_refuse_un_autre_type(parc):
    with pytest.raises(ValidationError):
        armement.appliquer(parc["ccf"], parc["e1"], parc["referent"])


# --- Écrans -----------------------------------------------------------------------------------------------


def test_ecran_appliquer_montre_le_diff_puis_applique(client, parc):
    r = parc["referent"]
    armement.importer(parc["sdis"], MINI)
    armement.personnaliser(parc["e1"], r)
    sac_type = Compartiment.objects.get(type_engin=parc["vsav"], libelle="Sac PS")
    arbo.enregistrer_attendu(sac_type, {"libelle": "Garrot"}, r)
    connecter(client, r)
    url = reverse("materiel:armement_appliquer", args=[parc["vsav"].pk])
    page = client.get(url).content.decode()
    assert "VSAV 1" in page and "Garrot" in page and "Suit l'armement type" in page
    assert client.post(url, {"engin": [parc["e1"].pk]}).status_code == 302
    assert MaterielAttendu.objects.filter(compartiment__engin=parc["e1"], libelle="Garrot").exists()


def test_ecran_appliquer_reserve(client, parc, fabrique):
    agent = fabrique.utilisateur(Role.AGENT, cis=parc["a"])
    connecter(client, agent)
    assert client.get(reverse("materiel:armement_appliquer", args=[parc["vsav"].pk])).status_code == 403


def test_actions_de_l_ecran(client, parc):
    r = parc["referent"]
    armement.importer(parc["sdis"], MINI)
    connecter(client, r)
    url_engin = reverse("materiel:arborescence_action", args=["engin", parc["e2"].pk])
    assert client.post(url_engin, {"action": "personnaliser"}).status_code == 302
    assert armement.a_une_surcharge(parc["e2"])
    cabine = Compartiment.objects.get(type_engin=parc["vsav"], libelle="Cabine")
    url_type = reverse("materiel:arborescence_action", args=["type", parc["vsav"].pk])
    client.post(url_type, {"action": "partie", "compartiment": cabine.pk, "partie": "equipier"})
    client.post(url_type, {"action": "couleur", "compartiment": cabine.pk, "couleur": "bleue"})
    cabine.refresh_from_db()
    assert (cabine.partie, cabine.couleur) == ("equipier", "bleue")
    client.post(url_type, {"action": "ajouter", "libelle": "Pompe", "partie": "conducteur"})
    assert Compartiment.objects.get(libelle="Pompe").partie == "conducteur"
    page = client.get(reverse("materiel:arborescence", args=["type", parc["vsav"].pk])).content.decode()
    assert "Appliquer aux engins du type" in page and "Partie conducteur" in page and "non doté" in page


# --- T110 / RF-34 : les fiches d'armement font l'armement par défaut ----------------------------


def test_initialiser_referentiels_charge_les_fiches(parc):
    """CA-34a : une instance neuve a le matériel attendu des fiches sans autre manipulation."""
    sortie = StringIO()
    call_command("initialiser_referentiels", code=parc["sdis"].code, stdout=sortie)
    assert "Fiches d'armement" in sortie.getvalue()
    assert Compartiment.objects.filter(type_engin=parc["vsav"]).exists()
    avant = _compte()
    call_command("initialiser_referentiels", code=parc["sdis"].code, stdout=StringIO())
    assert _compte() == avant  # rejouable sans doublon
    resume = arbo.resume_armement(parc["e1"])
    assert not resume.propre and resume.lignes > 0 and resume.emplacements


def test_initialiser_referentiels_sans_armement(parc):
    call_command("initialiser_referentiels", code=parc["sdis"].code, sans_armement=True, stdout=StringIO())
    assert not Compartiment.objects.filter(type_engin=parc["vsav"]).exists()


def test_charger_les_fiches_depuis_le_parc(client, parc, fabrique):
    """CA-34b : action du parc, réservée aux rôles qui gèrent l'armement, idempotente, bilan affiché."""
    url = reverse("materiel:charger_fiches_armement")
    agent = fabrique.utilisateur(Role.AGENT, cis=parc["a"])
    connecter(client, agent)
    assert client.post(url, {"cis": parc["a"].pk}).status_code == 403
    assert not Compartiment.objects.exists()

    connecter(client, parc["referent"])
    reponse = client.post(url, {"cis": parc["a"].pk}, follow=True)
    contenu = reponse.content.decode()
    assert "Fiches d&#x27;armement chargées" in contenu or "Fiches d'armement chargées" in contenu
    avant = _compte()
    assert avant[0] > 0
    reponse = client.post(url, {"cis": parc["a"].pk}, follow=True)
    assert "déjà chargées" in reponse.content.decode() and _compte() == avant

    page = client.get(reverse("materiel:engin", args=[parc["e1"].pk])).content.decode()
    assert "armement type VSAV" in page and "Aucun armement pour le type" not in page
