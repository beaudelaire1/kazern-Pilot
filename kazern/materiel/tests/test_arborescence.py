"""Arborescence du matériel par engin (P4) : structure, seuils, photos, fiche générée, droits, journal."""

from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.materiel import arborescence as arbo
from kazern.materiel.models import Article, Compartiment, Engin, MaterielAttendu, TypeEngin
from kazern.verifications import services as verifs
from kazern.verifications.models import Gabarit


@pytest.fixture
def fpt(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="FPX", libelle="Fourgon test")
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="FPX 1")
    referent = fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=cis)
    ari = Article.objects.create(sdis=org["sdis"], code="ARI", libelle="Appareil respiratoire")
    return {"cis": cis, "type": type_engin, "engin": engin, "referent": referent, "ari": ari, **org}


def _image(format_="PNG", taille=(64, 48)):
    sortie = BytesIO()
    Image.new("RGB", taille, (200, 30, 30)).save(sortie, format_)
    return SimpleUploadedFile(f"photo.{format_.lower()}", sortie.getvalue(), content_type=f"image/{format_.lower()}")


def _arbre_simple(fpt):
    r = fpt["referent"]
    cabine = arbo.ajouter_compartiment(fpt["type"], "Cabine", r)
    coffre = arbo.ajouter_compartiment(fpt["type"], "Coffre AR gauche", r)
    etagere = arbo.ajouter_compartiment(fpt["type"], "Étagère haute", r, parent=coffre)
    return cabine, coffre, etagere


# --- Structure (P4.1) -----------------------------------------------------------------------------


def test_emplacements_imbriques_et_ordonnes(fpt):
    cabine, coffre, etagere = _arbre_simple(fpt)
    racines = arbo.arbre(fpt["type"])
    assert [n.compartiment for n in racines] == [cabine, coffre]
    assert [n.compartiment for n in racines[1].enfants] == [etagere]
    assert racines[1].enfants[0].chemin == "Coffre AR gauche › Étagère haute"
    assert racines[1].enfants[0].niveau == 1


def test_monter_descendre(fpt):
    cabine, coffre, _ = _arbre_simple(fpt)
    arbo.deplacer(coffre, -1, fpt["referent"])
    assert [n.compartiment for n in arbo.arbre(fpt["type"])] == [coffre, cabine]
    arbo.deplacer(coffre, -1, fpt["referent"])  # déjà en tête : rien ne bouge
    assert [n.compartiment for n in arbo.arbre(fpt["type"])] == [coffre, cabine]


def test_changer_de_parent_sans_boucle(fpt):
    cabine, coffre, etagere = _arbre_simple(fpt)
    arbo.changer_parent(cabine, etagere, fpt["referent"])
    assert arbo.aplatir(arbo.arbre(fpt["type"]))[-1].chemin == "Coffre AR gauche › Étagère haute › Cabine"
    with pytest.raises(ValidationError, match="lui-même"):
        arbo.changer_parent(coffre, cabine, fpt["referent"])  # cabine est désormais une descendante du coffre
    with pytest.raises(ValidationError, match="lui-même"):
        arbo.changer_parent(coffre, coffre, fpt["referent"])


def test_parent_d_un_autre_engin_refuse(fpt):
    cabine, _, _ = _arbre_simple(fpt)
    propre = arbo.ajouter_compartiment(fpt["engin"], "Cabine FPX 1", fpt["referent"])
    with pytest.raises(ValidationError, match="autre engin"):
        arbo.changer_parent(propre, cabine, fpt["referent"])
    with pytest.raises(ValidationError, match="autre engin"):
        arbo.ajouter_compartiment(fpt["engin"], "Sac", fpt["referent"], parent=cabine)


def test_archiver_emporte_les_sous_emplacements_et_se_restaure(fpt):
    cabine, coffre, etagere = _arbre_simple(fpt)
    assert arbo.archiver(coffre, fpt["referent"]) == 2
    assert [n.compartiment for n in arbo.aplatir(arbo.arbre(fpt["type"]))] == [cabine]
    with pytest.raises(ValidationError, match="parent"):
        arbo.restaurer(Compartiment.objects.get(pk=etagere.pk), fpt["referent"])
    arbo.restaurer(Compartiment.objects.get(pk=coffre.pk), fpt["referent"])
    assert Compartiment.objects.get(pk=coffre.pk).actif


def test_un_seul_proprietaire_en_base(fpt):
    from django.db import IntegrityError, transaction

    with transaction.atomic(), pytest.raises(IntegrityError):
        Compartiment.objects.create(type_engin=fpt["type"], engin=fpt["engin"], libelle="Ambigu")
    with transaction.atomic(), pytest.raises(IntegrityError):
        Compartiment.objects.create(libelle="Orphelin")


def test_arborescence_effective(fpt):
    _arbre_simple(fpt)
    assert arbo.arborescence_effective(fpt["engin"]) == fpt["type"]
    arbo.ajouter_compartiment(fpt["engin"], "Cabine", fpt["referent"])
    assert arbo.arborescence_effective(fpt["engin"]) == fpt["engin"]


# --- Matériel attendu (P4.2) ----------------------------------------------------------------------


def test_materiel_attendu_et_seuils(fpt):
    _, coffre, _ = _arbre_simple(fpt)
    a = arbo.enregistrer_attendu(
        coffre,
        {"article": fpt["ari"], "quantite": "4", "pression_min": "280,5", "peremption": "1"},
        fpt["referent"],
    )
    assert (a.nom, a.quantite, str(a.pression_min), a.peremption) == ("Appareil respiratoire", 4, "280.5", True)
    g = arbo.enregistrer_attendu(coffre, {"libelle": "Groupe électrogène", "carburant_min": "75"}, fpt["referent"])
    assert g.carburant_min == 75 and g.quantite == 1
    assert [x.nom for x in arbo.arbre(fpt["type"])[1].attendus] == ["Appareil respiratoire", "Groupe électrogène"]
    arbo.deplacer_attendu(g, -1, fpt["referent"])
    assert [x.nom for x in arbo.arbre(fpt["type"])[1].attendus] == ["Groupe électrogène", "Appareil respiratoire"]


@pytest.mark.parametrize(
    ("donnees", "message"),
    [
        ({}, "article ou nommez"),
        ({"libelle": "X", "quantite": "-1"}, "Quantité"),
        ({"libelle": "X", "carburant_min": "120"}, "carburant"),
        ({"libelle": "X", "pression_min": "-3"}, "Pression"),
        ({"libelle": "X", "pression_min": "abc"}, "Pression"),
    ],
)
def test_materiel_attendu_invalide(fpt, donnees, message):
    cabine, _, _ = _arbre_simple(fpt)
    with pytest.raises(ValidationError, match=message):
        arbo.enregistrer_attendu(cabine, donnees, fpt["referent"])


# --- Photos (P4.3) --------------------------------------------------------------------------------


def test_photo_recompressee_sans_metadonnees(fpt):
    cabine, _, _ = _arbre_simple(fpt)
    photo = arbo.definir_photo(cabine, _image("PNG", (2600, 1300)), fpt["referent"])
    image = Image.open(BytesIO(bytes(photo.contenu)))
    assert image.format == "JPEG" and max(image.size) == arbo.COTE_MAX
    assert not image.getexif()
    ancienne = photo.pk
    arbo.definir_photo(cabine, _image("JPEG"), fpt["referent"])
    assert not type(photo).objects.filter(pk=ancienne).exists()  # l'ancienne photo est supprimée


def test_photo_refuse_un_faux_fichier_image(fpt):
    cabine, _, _ = _arbre_simple(fpt)
    faux = SimpleUploadedFile("photo.jpg", b"<?php echo 1; ?>", content_type="image/jpeg")
    with pytest.raises(ValidationError, match="image lisible"):
        arbo.definir_photo(cabine, faux, fpt["referent"])
    gif = BytesIO()
    Image.new("RGB", (8, 8)).save(gif, "GIF")
    with pytest.raises(ValidationError, match="Formats"):
        arbo.definir_photo(cabine, SimpleUploadedFile("a.jpg", gif.getvalue()), fpt["referent"])


def test_photo_trop_lourde(fpt, monkeypatch):
    cabine, _, _ = _arbre_simple(fpt)
    monkeypatch.setattr(arbo, "TAILLE_MAX_PHOTO", 10)
    with pytest.raises(ValidationError, match="trop lourde"):
        arbo.definir_photo(cabine, _image(), fpt["referent"])


def test_photo_privee(client, fpt, fabrique):
    cabine, _, _ = _arbre_simple(fpt)
    photo = arbo.definir_photo(cabine, _image(), fpt["referent"])
    url = reverse("materiel:photo", args=[photo.pk])
    assert client.get(url).status_code == 302  # anonyme : connexion
    connecter(client, fabrique.utilisateur(Role.CHEF_GARDE, cis=fpt["b"]))  # centre sans engin de ce type
    assert client.get(url).status_code == 403
    connecter(client, fabrique.utilisateur(Role.CHEF_GARDE, cis=fpt["a"]))
    reponse = client.get(url)
    assert reponse.status_code == 200 and reponse["Content-Type"] == "image/jpeg"
    assert "private" in reponse["Cache-Control"]


# --- Fiche générée (P4.4) -------------------------------------------------------------------------


def test_fiche_generee_depuis_l_arborescence(fpt):
    cabine, coffre, etagere = _arbre_simple(fpt)
    arbo.enregistrer_attendu(cabine, {"libelle": "Lampe", "quantite": "2"}, fpt["referent"])
    ari = arbo.enregistrer_attendu(
        etagere, {"article": fpt["ari"], "quantite": "4", "pression_min": "280", "peremption": "1"}, fpt["referent"]
    )
    arbo.definir_photo(etagere, _image(), fpt["referent"])
    version = arbo.generer_gabarit(fpt["type"], fpt["referent"])
    sections = version.sections()
    assert [s["titre"] for s in sections] == [
        "Cabine",
        "Coffre AR gauche › Étagère haute",
    ]  # le coffre vide n'a pas d'étape
    assert sections[1]["illustration"] == Compartiment.objects.get(pk=etagere.pk).photo_id
    types = [(e["type"], e["libelle"]) for e in sections[1]["elements"]]
    assert types == [
        ("quantite", "Appareil respiratoire"),
        ("valeur", "Appareil respiratoire — pression"),
        ("etat", "Appareil respiratoire — péremption non dépassée"),
    ]
    assert sections[1]["elements"][1]["min"] == 280.0 and sections[1]["elements"][1]["critique"]
    verifs.valider_structure(version.structure)  # publiable telle quelle
    assert version.brouillon and version.gabarit.type_engin == fpt["type"]
    # Une deuxième génération met à jour le même brouillon, sans créer un autre gabarit.
    arbo.archiver_attendu(MaterielAttendu.objects.get(pk=ari.pk), fpt["referent"])
    version2 = arbo.generer_gabarit(fpt["type"], fpt["referent"])
    assert version2.pk == version.pk and len(version2.sections()) == 1
    assert Gabarit.objects.filter(nom="Matériel — FPX").count() == 1
    # Après publication, la génération suivante ouvre un nouveau brouillon v2.
    verifs.publier(version2, fpt["referent"])
    assert arbo.generer_gabarit(fpt["type"], fpt["referent"]).numero == 2


def test_fiche_generee_vide_refusee(fpt):
    _arbre_simple(fpt)
    with pytest.raises(ValidationError, match="matériel attendu"):
        arbo.generer_gabarit(fpt["type"], fpt["referent"])


def test_saisie_affiche_les_photos(client, fpt):
    from kazern.materiel.models import Compartiment as C

    _, _, etagere = _arbre_simple(fpt)
    a = arbo.enregistrer_attendu(etagere, {"libelle": "Lampe"}, fpt["referent"])
    arbo.definir_photo(etagere, _image(), fpt["referent"])
    arbo.definir_photo(a, _image(), fpt["referent"])
    version = arbo.generer_gabarit(fpt["type"], fpt["referent"])
    verifs.publier(version, fpt["referent"])
    # Rendu de l'écran de saisie terrain (le droit de saisir est testé côté vérifications).
    from django.contrib.messages.storage.fallback import FallbackStorage
    from django.test import RequestFactory

    from kazern.verifications.views import _rendre_saisie

    requete = RequestFactory().get("/")
    requete.user, requete.session = fpt["referent"], client.session
    requete._messages = FallbackStorage(requete)
    html = _rendre_saisie(requete, engin=fpt["engin"], version=version).content.decode()
    assert reverse("materiel:photo", args=[C.objects.get(pk=etagere.pk).photo_id]) in html
    assert reverse("materiel:photo", args=[MaterielAttendu.objects.get(pk=a.pk).photo_id]) in html


# --- Droits et journal (P4.5) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "modifiable"),
    [
        (Role.CHEF_CENTRE, True),
        (Role.REFERENT_FORMATION, True),
        (Role.REFERENT_MATERIEL, True),
        (Role.CHEF_GARDE, False),
        (Role.AGENT, False),
    ],
)
def test_droits_de_modification(client, fpt, fabrique, role, modifiable):
    utilisateur = fabrique.utilisateur(role, cis=fpt["a"])
    connecter(client, utilisateur)
    page = client.get(reverse("materiel:arborescence", args=["engin", fpt["engin"].pk]))
    assert page.status_code == 200
    assert ("Nouvel emplacement principal" in page.content.decode()) is modifiable
    reponse = client.post(
        reverse("materiel:arborescence_action", args=["engin", fpt["engin"].pk]),
        {"action": "ajouter", "libelle": "Cabine"},
    )
    assert reponse.status_code == (302 if modifiable else 403)
    assert Compartiment.objects.filter(engin=fpt["engin"]).exists() is modifiable


def test_hors_perimetre(client, fpt, fabrique):
    connecter(client, fabrique.utilisateur(Role.CHEF_CENTRE, cis=fpt["b"]))
    assert client.get(reverse("materiel:arborescence", args=["engin", fpt["engin"].pk])).status_code == 403


def test_ecran_complet_et_journal(client, fpt):
    connecter(client, fpt["referent"])
    url = reverse("materiel:arborescence_action", args=["type", fpt["type"].pk])
    client.post(url, {"action": "ajouter", "libelle": "Coffre 1"})
    coffre = Compartiment.objects.get(libelle="Coffre 1")
    client.post(url, {"action": "ajouter", "libelle": "Sac", "parent": coffre.pk})
    client.post(
        url, {"action": "ajouter_attendu", "compartiment": coffre.pk, "libelle": "Tronçonneuse", "carburant_min": "50"}
    )
    client.post(url, {"action": "photo", "compartiment": coffre.pk, "photo": _image()})
    client.post(url, {"action": "renommer", "compartiment": coffre.pk, "libelle": "Coffre AR"})
    page = client.get(reverse("materiel:arborescence", args=["type", fpt["type"].pk])).content.decode()
    assert "Coffre AR" in page and "Sac" in page and "Tronçonneuse" in page and "carburant ≥ 50 %" in page
    reponse = client.post(url, {"action": "generer"})
    assert reponse.status_code == 302 and "/verifications/gabarits/" in reponse["Location"]
    journal = EvenementAudit.objects.filter(acteur=fpt["referent"])
    assert journal.filter(action=EvenementAudit.Action.CREATION).count() >= 3
    assert journal.filter(action=EvenementAudit.Action.MODIFICATION).count() >= 3


def test_requetes_bornees(client, fpt, django_assert_max_num_queries):
    cabine, coffre, etagere = _arbre_simple(fpt)
    for c in (cabine, coffre, etagere):
        for i in range(5):
            arbo.enregistrer_attendu(c, {"article": fpt["ari"], "libelle": f"M{i}"}, fpt["referent"])
    connecter(client, fpt["referent"])
    with django_assert_max_num_queries(20):
        assert client.get(reverse("materiel:arborescence", args=["type", fpt["type"].pk])).status_code == 200
