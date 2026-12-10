"""Documents du centre : rédaction, numérotation, diffusion, accusés de lecture, visibilité, PDF, charte."""

from datetime import date
from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.documents import services
from kazern.documents.models import Charte, DocumentCIS
from kazern.documents.nettoyage import nettoyer, texte_vers_html
from kazern.notifications.models import Notification


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis, first_name="Paul", last_name="Chef")
    garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis)
    sapeur = fabrique.utilisateur(Role.AGENT, cis=cis)
    agent = fabrique.agent(cis, utilisateur=sapeur)
    # Sapeur sans habilitation : simple compte d'agent affecté au centre.
    compte_seul = fabrique.utilisateur(Role.AGENT, cis=org["b"])
    affecte = fabrique.agent(cis, utilisateur=compte_seul)
    autre_centre = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["b"])
    rh_sdis = fabrique.utilisateur(Role.GESTIONNAIRE_RH, sdis=org["sdis"])
    return {
        "rh_sdis": rh_sdis,
        "cis": cis,
        "chef": chef,
        "garde": garde,
        "sapeur": sapeur,
        "agent": agent,
        "compte_seul": compte_seul,
        "affecte": affecte,
        "autre_centre": autre_centre,
    }


def _brouillon(centre, type_="note_service", auteur=None, **champs):
    valeurs = {
        "cis": centre["cis"],
        "type": type_,
        "objet": "Tenue de garde",
        "date_document": date(2026, 12, 9),
        "corps": "Port de la tenue complète.\n\n- Casque\n- Gants",
        "signataire": "Lieutenant CHEF Paul",
    } | champs
    return services.enregistrer_brouillon(DocumentCIS(**valeurs), auteur or centre["chef"])


# --- Texte riche ----------------------------------------------------------------------------------


def test_nettoyage_retire_scripts_attributs_et_liens_piegés():
    html = nettoyer(
        '<p onclick="x()" style="color:red">Bonjour <script>alert(1)</script><b>chef</b></p>'
        '<img src=x onerror=alert(1)><a href="javascript:alert(1)">lien</a><iframe src="//x"></iframe>'
    )
    assert html == "<p>Bonjour <strong>chef</strong></p>lien"


def test_nettoyage_garde_la_mise_en_forme_utile_et_referme_les_balises():
    assert nettoyer("<h1>Titre</h1><ul><li>un<li>deux</ul><p><i>fin") == (
        "<h3>Titre</h3><ul><li>un</li><li>deux</li></ul><p><em>fin</em></p>"
    )
    assert nettoyer("<p>a &lt; b &amp; c</p>") == "<p>a &lt; b &amp; c</p>"


def test_texte_brut_mis_en_paragraphes_et_listes():
    assert (
        texte_vers_html("Intro\n- un\n- deux\n\nFin <b>")
        == "<p>Intro</p><ul><li>un</li><li>deux</li></ul><p>Fin &lt;b&gt;</p>"
    )


# --- Rédaction et numérotation --------------------------------------------------------------------


def test_brouillon_nettoye_journalise_et_sans_numero(centre):
    document = _brouillon(centre, corps="<p>Texte<script>x</script></p>")
    assert document.corps == "<p>Texte</p>"
    assert document.reference == ""
    assert EvenementAudit.objects.filter(action="creation", objet_id=str(document.pk)).exists()


def test_numerotation_par_type_et_par_annee(centre):
    premiere = services.diffuser(_brouillon(centre), [centre["sapeur"]], centre["chef"])
    seconde = services.diffuser(_brouillon(centre, objet="Autre"), [centre["sapeur"]], centre["chef"])
    compte_rendu = services.diffuser(
        _brouillon(centre, "compte_rendu", champs={"date_reunion": "2026-12-09T18:00"}),
        [centre["garde"]],
        centre["chef"],
    )
    annee_suivante = services.diffuser(
        _brouillon(centre, date_document=date(2027, 1, 2)), [centre["sapeur"]], centre["chef"]
    )
    assert premiere.reference == "A-NS-2026-001"
    assert seconde.reference == "A-NS-2026-002"
    assert compte_rendu.reference == "A-CR-2026-001"
    assert annee_suivante.reference == "A-NS-2027-001"


def test_document_diffuse_fige(centre):
    document = services.diffuser(_brouillon(centre), [centre["sapeur"]], centre["chef"])
    document.objet = "Changé"
    with pytest.raises(ValidationError):
        services.enregistrer_brouillon(document, centre["chef"])
    with pytest.raises(ValidationError):
        services.diffuser(document, [centre["sapeur"]], centre["chef"])
    with pytest.raises(ValidationError):
        services.supprimer_brouillon(document, centre["chef"])


# --- Diffusion, lecture, visibilité ---------------------------------------------------------------


def test_diffusion_notifie_et_accuse_de_lecture(centre):
    document = services.diffuser(_brouillon(centre), [centre["sapeur"], centre["garde"]], centre["chef"])
    assert Notification.objects.filter(destinataire=centre["sapeur"], categorie="documents").exists()
    assert list(services.a_lire(centre["sapeur"]))[0].document == document
    assert services.accuser_lecture(document, centre["sapeur"])
    assert not services.accuser_lecture(document, centre["sapeur"])  # une seule fois
    assert not list(services.a_lire(centre["sapeur"]))
    assert services.relancer(document, centre["chef"]) == 1  # le chef de garde n'a pas lu


def test_note_de_service_lue_par_tout_le_centre_sans_etre_destinataire(centre):
    document = services.diffuser(_brouillon(centre), [centre["garde"]], centre["chef"])
    assert document.roles_lecteurs == []  # rien de coché à la création directe
    document.roles_lecteurs = [Role.AGENT]
    document.save()
    assert services.peut_lire(centre["sapeur"], document)
    assert services.peut_lire(centre["compte_seul"], document)  # affecté au centre, habilité ailleurs
    assert not services.peut_lire(centre["autre_centre"], document)


def test_brouillon_invisible_sauf_auteur_et_chef_de_centre(centre):
    document = _brouillon(centre, "compte_rendu", auteur=centre["garde"], champs={"date_reunion": "2026-12-09T18:00"})
    assert services.peut_lire(centre["garde"], document)
    assert services.peut_lire(centre["chef"], document)
    assert not services.peut_lire(centre["sapeur"], document)


def test_remarque_confidentielle_et_agent_concerne_destinataire_d_office(centre):
    document = _brouillon(
        centre,
        "remarque",
        auteur=centre["garde"],
        agent_concerne=centre["agent"],
        champs={"concerne": "Sapeur"},
        roles_lecteurs=[Role.AGENT],
    )
    assert document.roles_lecteurs == []  # un document confidentiel n'est jamais lu en bloc
    # Le chef de garde n'est pas valideur : il soumet, le chef de centre signe, puis il diffuse.
    with pytest.raises(ValidationError):
        services.diffuser(document, [], centre["garde"])
    services.soumettre(document, centre["garde"])
    services.valider(document, centre["chef"])
    document.refresh_from_db()
    document = services.diffuser(document, [], centre["garde"])
    assert document.destinataires.get().utilisateur == centre["sapeur"]
    assert services.peut_lire(centre["sapeur"], document)
    assert not services.peut_lire(centre["compte_seul"], document)


def test_diffusion_sans_destinataire_refusee(centre):
    with pytest.raises(ValidationError):
        services.diffuser(_brouillon(centre), [], centre["chef"])


# --- Écrans ---------------------------------------------------------------------------------------


def test_redaction_guidee_puis_diffusion_au_centre(client, centre):
    connecter(client, centre["chef"])
    assert client.get(reverse("documents:nouveau")).status_code == 200  # choix du type
    page = client.get(reverse("documents:nouveau") + "?type=convocation")
    assert "Date et heure" in page.content.decode()
    reponse = client.post(
        reverse("documents:nouveau"),
        {
            "type": "note_service",
            "cis": centre["cis"].pk,
            "objet": "Tenue",
            "date_document": "2026-12-09",
            "c_application": "2026-12-15",
            "corps": "<p>Texte <b>gras</b></p><script>x</script>",
            "signataire": "Paul CHEF",
            "qualite_signataire": "Chef de centre",
            "roles_lecteurs": [Role.CHEF_AGRES],
        },
    )
    document = DocumentCIS.objects.get()
    assert reponse.status_code == 302
    assert document.corps == "<p>Texte <strong>gras</strong></p>"
    assert document.champs == {"application": "2026-12-15"}
    assert document.roles_lecteurs == [Role.CHEF_AGRES]
    reponse = client.post(reverse("documents:diffuser", args=[document.uid]), {"groupes": ["tous"]})
    document.refresh_from_db()
    assert reponse.status_code == 302
    assert document.reference == "A-NS-2026-001"
    destinataires = set(document.destinataires.values_list("utilisateur_id", flat=True))
    assert {centre["sapeur"].pk, centre["garde"].pk, centre["compte_seul"].pk} <= destinataires
    assert centre["autre_centre"].pk not in destinataires
    assert centre["rh_sdis"].pk not in destinataires  # habilité sur tout le SDIS : pas « personnel du centre »


def test_sapeur_lit_et_confirme(client, centre):
    document = services.diffuser(_brouillon(centre), [centre["sapeur"]], centre["chef"])
    connecter(client, centre["sapeur"])
    page = client.get(reverse("documents:document", args=[document.uid]))
    assert "ai lu et pris connaissance" in page.content.decode()
    assert "Accusés de lecture" not in page.content.decode()  # suivi réservé à l'encadrement
    client.post(reverse("documents:lu", args=[document.uid]))
    assert document.destinataires.get().lu_le is not None
    assert client.get(reverse("documents:index")).status_code == 200


def test_document_hors_droits_refuse_et_journalise(client, centre):
    document = _brouillon(centre)
    connecter(client, centre["sapeur"])
    assert client.get(reverse("documents:document", args=[document.uid])).status_code == 403
    assert client.get(reverse("documents:pdf", args=[document.uid])).status_code == 403
    assert EvenementAudit.objects.filter(action="refus").exists()
    connecter(client, centre["sapeur"])
    assert client.get(reverse("documents:nouveau")).status_code == 403


def test_apercu_autonome_dans_un_cadre_et_pdf(client, centre):
    document = services.diffuser(
        _brouillon(
            centre,
            "convocation",
            agent_concerne=centre["agent"],
            champs={"rendez_vous": "2026-12-20T08:30", "lieu": "CIS", "motif": "Visite"},
        ),
        [],
        centre["chef"],
    )
    connecter(client, centre["chef"])
    apercu = client.get(reverse("documents:apercu", args=[document.uid]))
    contenu = apercu.content.decode()
    assert apercu["X-Frame-Options"] == "SAMEORIGIN"
    assert "script-src" not in apercu["Content-Security-Policy"]
    assert "A-CONV-2026-001" in contenu and "Visite" in contenu and "20 décembre 2026" in contenu
    pdf = client.get(reverse("documents:pdf", args=[document.uid]))
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert EvenementAudit.objects.filter(action="export", objet_id=str(document.pk)).exists()


# --- Charte -----------------------------------------------------------------------------------------


def _image(format_="PNG", taille=(1200, 800)):
    sortie = BytesIO()
    Image.new("RGBA" if format_ == "PNG" else "RGB", taille, (200, 20, 30, 255)[: 4 if format_ == "PNG" else 3]).save(
        sortie, format_
    )
    return SimpleUploadedFile(f"logo.{format_.lower()}", sortie.getvalue(), content_type=f"image/{format_.lower()}")


def test_charte_logos_coordonnees_et_couleur(client, centre):
    connecter(client, centre["chef"])
    assert "Charte des documents" in client.get(reverse("parametrage:index")).content.decode()
    reponse = client.post(
        reverse("documents:charte") + f"?cis={centre['cis'].pk}",
        {
            "cis": centre["cis"].pk,
            "intitule": "SDIS de la Guyane",
            "adresse": "1 route du centre\n97351 Matoury",
            "telephone": "0594 00 00 00",
            "ville": "Matoury",
            "couleur": "#1c2a44",
            "fichier_logo_pompiers": _image(),
            "fichier_logo_cis": _image("JPEG"),
        },
    )
    assert reponse.status_code == 302
    charte = Charte.objects.get(cis=centre["cis"])
    assert charte.couleur == "#1C2A44"
    with Image.open(BytesIO(bytes(charte.logo_pompiers))) as logo:
        assert logo.format == "PNG" and max(logo.size) == services.LOGO_COTE_MAX
    document = services.diffuser(_brouillon(centre), [centre["sapeur"]], centre["chef"])
    contenu = client.get(reverse("documents:apercu", args=[document.uid])).content.decode()
    assert "data:image/png;base64," in contenu and "0594 00 00 00" in contenu and "#1C2A44" in contenu
    assert client.get(reverse("documents:charte_apercu") + f"?cis={centre['cis'].pk}").status_code == 200


def test_charte_refuse_couleur_illisible_et_fichier_non_image(client, centre):
    connecter(client, centre["chef"])
    reponse = client.post(
        reverse("documents:charte"),
        {
            "cis": centre["cis"].pk,
            "couleur": "#FFFF00",
            "fichier_logo_cis": SimpleUploadedFile("x.png", b"pas une image"),
        },
    )
    assert reponse.status_code == 200
    assert not Charte.objects.exists()


def test_charte_reservee_au_chef_de_centre(client, centre):
    connecter(client, centre["garde"])
    assert client.get(reverse("documents:charte")).status_code == 403
