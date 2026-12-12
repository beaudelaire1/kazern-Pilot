"""Espace du sapeur : menu de base, compétences, obligations, synthèse par grade, photo d'identité."""

from datetime import date, timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.competences.models import CompetenceAgent
from kazern.comptes.models import Role
from kazern.core.navigation import modules_pour
from kazern.personnel import espace, photos
from kazern.personnel.models import Aptitude, Grade, PhotoAgent

pytestmark = pytest.mark.django_db


@pytest.fixture
def sapeur(org, fabrique):
    compte = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    agent = fabrique.agent(org["a"], utilisateur=compte, grade=Grade.objects.get(sdis=org["sdis"], code="SAP1"))
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    jour = timezone.localdate()
    Aptitude.objects.create(
        agent=agent,
        statut="apte",
        decide_le=jour - timedelta(days=300),
        valide_jusqu_au=jour + timedelta(days=30),
        prochaine_visite=jour + timedelta(days=20),
        saisi_par=referent,
    )
    # EQ_SAP : recyclage valide ; COD_VSAV : validité de 36 mois dépassée.
    CompetenceAgent.objects.create(
        agent=agent, competence=org["competences"]["EQ_SAP"], obtenue_le=date(2020, 1, 1), derniere_validation=jour
    )
    CompetenceAgent.objects.create(
        agent=agent,
        competence=org["competences"]["COD_VSAV"],
        obtenue_le=date(2015, 1, 1),
        derniere_validation=date(2018, 1, 1),
    )
    return {"compte": compte, "agent": agent}


def test_menu_de_base_du_sapeur(sapeur):
    libelles = [m.libelle for m in modules_pour(sapeur["compte"], est_agent=True)]
    for attendu in (
        "Tableau de bord",
        "Planning des gardes",
        "Engins et matériel",
        "Mes compétences",
        "Mes données",
        "Visite médicale et obligations",
    ):
        assert attendu in libelles
    # La vérification se fait depuis « Engins et matériel » (bouton « Faire une vérification »).
    assert "Vérifications" not in libelles
    assert "Effectifs par grade" not in libelles and "Paramétrage" not in libelles


def test_obligations_classees_par_etat(sapeur):
    par_libelle = {o.libelle: o for o in espace.obligations(sapeur["agent"])}
    assert par_libelle["Aptitude médicale"].etat == espace.A_VENIR  # fin de validité dans 30 jours
    assert par_libelle["Visite médicale d'aptitude (VMA)"].etat == espace.A_VENIR
    recyclage = next(o for o in par_libelle.values() if o.nature == "recyclage" and "VSAV" in o.libelle)
    assert recyclage.etat == espace.A_REFAIRE
    fmpa = next(o for o in par_libelle.values() if o.nature == "fmpa")
    assert fmpa.etat == espace.A_REFAIRE and fmpa.progression == (0.0, 12.0)


def test_inaptitude_rend_l_obligation_invalide(sapeur, fabrique, org):
    Aptitude.objects.create(
        agent=sapeur["agent"],
        statut="inapte_temp",
        decide_le=timezone.localdate(),
        saisi_par=fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"]),
    )
    aptitude = next(o for o in espace.obligations(sapeur["agent"]) if o.nature == "aptitude")
    assert aptitude.etat == espace.INVALIDE


def test_ecrans_du_sapeur(client, sapeur):
    connecter(client, sapeur["compte"])
    page = client.get(reverse("personnel:mes_obligations")).content.decode()
    assert "Recyclage Conducteur VSAV" in page and "À refaire" in page
    page = client.get(reverse("personnel:mes_competences")).content.decode()
    assert "Conducteur VSAV" in page and "Expirée" in page
    accueil = client.get(reverse("core:accueil")).content.decode()
    assert "Mes obligations" in accueil
    # La synthèse par grade est réservée à l'encadrement et aux RH.
    assert client.get(reverse("personnel:par_grade")).status_code == 403


def test_synthese_par_grade(client, sapeur, fabrique, org):
    lignes = espace.par_grade([sapeur["agent"]])
    assert len(lignes) == 1
    ligne = lignes[0]
    assert (ligne.effectif, ligne.aptes, ligne.competences_a_jour, ligne.en_retard) == (1, 1, 0, 1)
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    connecter(client, chef)
    reponse = client.get(reverse("personnel:par_grade"))
    assert reponse.status_code == 200
    page = reponse.content.decode()
    assert "<svg" in page and "Sapeur 1re classe" in page and 'style="' not in page


def _image(format_="JPEG", taille=(1200, 800), exif=True):
    image = Image.new("RGB", taille, (200, 30, 30))
    sortie = BytesIO()
    if exif and format_ == "JPEG":
        donnees = Image.Exif()
        donnees[0x010F] = "Fabricant"  # Make
        donnees[0x0110] = "Telephone"  # Model
        image.save(sortie, format_, exif=donnees.tobytes())
    else:
        image.save(sortie, format_)
    return SimpleUploadedFile(f"photo.{format_.lower()}", sortie.getvalue(), content_type=f"image/{format_.lower()}")


def test_photo_recadree_et_sans_exif():
    contenu = photos.preparer(_image())
    image = Image.open(BytesIO(contenu))
    assert image.format == "JPEG" and image.size == (photos.COTE, photos.COTE)
    assert not image.getexif() and "exif" not in image.info


def test_photo_refusee_si_trop_lourde_ou_illisible():
    from django.core.exceptions import ValidationError

    lourde = _image()
    lourde.size = photos.TAILLE_MAX + 1
    with pytest.raises(ValidationError):
        photos.preparer(lourde)
    with pytest.raises(ValidationError):
        photos.preparer(SimpleUploadedFile("faux.jpg", b"pas une image", content_type="image/jpeg"))
    gif = BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    with pytest.raises(ValidationError):
        photos.preparer(SimpleUploadedFile("anim.gif", gif.getvalue(), content_type="image/gif"))


def test_photo_droits_et_journal(client, sapeur, fabrique, org):
    agent = sapeur["agent"]
    connecter(client, sapeur["compte"])
    reponse = client.post(
        reverse("personnel:changer_photo", args=[agent.uid]), {"photo": _image("PNG"), "retour": "mes_donnees"}
    )
    assert reponse.status_code == 302 and reponse.url == reverse("personnel:mes_donnees")
    agent.refresh_from_db()
    assert agent.photo_maj and PhotoAgent.objects.filter(agent=agent).exists()
    assert EvenementAudit.objects.filter(action=EvenementAudit.Action.MODIFICATION, apres__photo="mise à jour").exists()
    url = reverse("personnel:photo", args=[agent.uid])
    assert client.get(url)["Content-Type"] == "image/jpeg"
    # Son chef de centre la voit ; un collègue ou un chef d'un autre centre, non.
    connecter(client, fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"]))
    assert client.get(url).status_code == 200
    collegue = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    fabrique.agent(org["a"], utilisateur=collegue)
    connecter(client, collegue)
    assert client.get(url).status_code == 403
    assert client.post(reverse("personnel:changer_photo", args=[agent.uid]), {"action": "retirer"}).status_code == 403
    connecter(client, fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["b"]))
    assert client.get(url).status_code == 403
    # Les RH du centre changent ou retirent la photo.
    connecter(client, fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"]))
    client.post(reverse("personnel:changer_photo", args=[agent.uid]), {"action": "retirer"})
    agent.refresh_from_db()
    assert agent.photo_maj is None and not PhotoAgent.objects.filter(agent=agent).exists()


def test_avatar_a_initiales_sans_photo(client, sapeur):
    connecter(client, sapeur["compte"])
    page = client.get(reverse("personnel:mes_donnees")).content.decode()
    agent = sapeur["agent"]
    assert f">{agent.prenom[0]}{agent.nom[0]}<".upper() in page.upper()
