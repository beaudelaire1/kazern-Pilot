"""P7 : modèles et champs de fusion, circuit de validation et de signature, versions figées, recherche,
classement, pièces jointes chiffrées."""

import io
import zipfile
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.documents import fusion, services
from kazern.documents.models import Classeur, DocumentCIS, ModeleDocument, PieceJointe, VersionDocument
from kazern.notifications.models import Notification

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis, first_name="Paul", last_name="Chef")
    garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis, first_name="Gilles", last_name="Garde")
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=cis)
    sapeur = fabrique.utilisateur(Role.AGENT, cis=cis)
    agent = fabrique.agent(cis, utilisateur=sapeur, nom="Durand", prenom="Léa")
    autre_chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["b"])
    return {
        "cis": cis,
        "b": org["b"],
        "chef": chef,
        "garde": garde,
        "rh": rh,
        "sapeur": sapeur,
        "agent": agent,
        "autre_chef": autre_chef,
    }


def _brouillon(centre, type_="compte_rendu", auteur=None, **champs):
    valeurs = {
        "cis": centre["cis"],
        "type": type_,
        "objet": "Manœuvre ARI",
        "date_document": date(2026, 12, 9),
        "corps": "<p>Exercice d'appareil respiratoire.</p>",
        "champs": {"date_reunion": "2026-12-09T18:00"},
    } | champs
    return services.enregistrer_brouillon(DocumentCIS(**valeurs), auteur or centre["garde"])


# --- Champs de fusion ----------------------------------------------------------------------------


def test_fusion_remplace_echappe_et_signale_les_manques(centre):
    centre["agent"].nom = "Durand<script>"
    centre["agent"].save()
    document = DocumentCIS(
        cis=centre["cis"],
        type="convocation",
        objet="Convocation de {{agent.nom}}",
        date_document=date(2026, 12, 9),
        corps="<p>{{ agent.identite }} au {{centre.nom}}</p>",
        agent_concerne=centre["agent"],
    )
    html = fusion.remplacer(document.corps, document, html=True)
    assert "DURAND&lt;SCRIPT&gt;" in html and "<script>" not in html.lower() and "Centre A" in html
    assert fusion.remplacer(document.objet, document, html=False) == "Convocation de DURAND<SCRIPT>"
    document.agent_concerne = None
    assert fusion.manquants(document) == ["agent.nom", "agent.identite"]
    assert '<mark class="fusion-manquante">[agent.identite ?]</mark>' in fusion.remplacer(
        document.corps, document, html=True, marquer=True
    )


def test_champ_de_fusion_inconnu_refuse(centre):
    with pytest.raises(ValidationError, match="agent.salaire"):
        _brouillon(centre, corps="<p>{{agent.salaire}}</p>")


# --- Modèles -------------------------------------------------------------------------------------


def test_modele_crud_et_redaction_depuis_le_modele(client, centre):
    connecter(client, centre["rh"])
    url = reverse("documents:modele_nouveau") + f"?cis={centre['cis'].pk}"
    reponse = client.post(
        url,
        {
            "cis": centre["cis"].pk,
            "type": "convocation",
            "nom": "Convocation VMA",
            "objet": "Visite médicale de {{agent.nom}}",
            "corps": "<p>{{agent.identite}} est convoqué(e).</p><script>alert(1)</script>",
        },
    )
    assert reponse.status_code == 302
    modele = ModeleDocument.objects.get(nom="Convocation VMA")
    assert "<script" not in modele.corps and modele.cis == centre["cis"]
    # Un type que le RH ne rédige pas n'est pas proposé.
    refus = client.post(url, {"cis": centre["cis"].pk, "type": "rapport", "nom": "X", "corps": "<p>x</p>"})
    assert refus.status_code == 200 and not ModeleDocument.objects.filter(nom="X").exists()
    # Champ inconnu refusé.
    inconnu = client.post(url, {"cis": centre["cis"].pk, "type": "convocation", "nom": "Y", "corps": "<p>{{x.y}}</p>"})
    assert inconnu.status_code == 200 and "x.y" in inconnu.content.decode()
    # Rédaction depuis le modèle : objet et texte repris.
    page = client.get(
        reverse("documents:nouveau") + f"?cis={centre['cis'].pk}&type=convocation&modele={modele.uid}"
    ).content.decode()
    assert "Visite médicale de {{agent.nom}}" in page and "Convocation VMA" in page
    # Modification, archivage, suppression (refusée une fois utilisé).
    client.post(
        reverse("documents:modele", args=[modele.uid]),
        {"cis": centre["cis"].pk, "type": "convocation", "nom": "Convocation VMA annuelle", "corps": "<p>Texte</p>"},
    )
    modele.refresh_from_db()
    assert modele.nom == "Convocation VMA annuelle"
    client.post(reverse("documents:modele_basculer", args=[modele.uid]))
    modele.refresh_from_db()
    assert not modele.actif
    DocumentCIS.objects.create(
        cis=centre["cis"],
        type="convocation",
        objet="o",
        date_document=date(2026, 12, 9),
        corps="<p>c</p>",
        auteur=centre["rh"],
        modele=modele,
    )
    client.post(reverse("documents:modele_supprimer", args=[modele.uid]))
    assert ModeleDocument.objects.filter(pk=modele.pk).exists()
    assert EvenementAudit.objects.filter(acteur=centre["rh"], objet_type__icontains="modele").count() >= 3


def test_modele_d_un_autre_centre_refuse(client, centre):
    modele = ModeleDocument.objects.create(
        cis=centre["b"], type="note_service", nom="Note B", corps="<p>b</p>", cree_par=centre["autre_chef"]
    )
    connecter(client, centre["chef"])
    assert client.get(reverse("documents:modele", args=[modele.uid])).status_code == 403
    reponse = client.get(
        reverse("documents:nouveau") + f"?cis={centre['cis'].pk}&type=note_service&modele={modele.uid}"
    )
    assert reponse.status_code == 403


# --- Circuit de validation et de signature -------------------------------------------------------


def test_soumission_renvoi_puis_signature(centre):
    document = _brouillon(centre)
    assert not services.peut_valider(centre["garde"], document)
    services.soumettre(document, centre["garde"])
    document.refresh_from_db()
    assert document.etat == DocumentCIS.Etat.SOUMIS
    assert Notification.objects.filter(destinataire=centre["chef"], titre__contains="à valider").exists()
    # Figé pendant la validation : ni modification ni pièce jointe.
    document.objet = "Changé"
    with pytest.raises(ValidationError):
        services.enregistrer_brouillon(document, centre["garde"])
    document.refresh_from_db()
    with pytest.raises(ValidationError, match="motif"):
        services.renvoyer(document, centre["chef"], "  ")
    services.renvoyer(document, centre["chef"], "Préciser les participants.")
    document.refresh_from_db()
    assert document.etat == DocumentCIS.Etat.BROUILLON and document.motif_rejet == "Préciser les participants."
    assert Notification.objects.filter(destinataire=centre["garde"], titre__contains="renvoyé").exists()
    document.champs = {"date_reunion": "2026-12-09T18:00", "participants": "Équipe A"}
    services.enregistrer_brouillon(document, centre["garde"])
    services.soumettre(document, centre["garde"])
    with pytest.raises(PermissionError):
        services.valider(document, centre["garde"])
    document = services.valider(document, centre["chef"], qualite="Chef de centre")
    assert document.etat == DocumentCIS.Etat.VALIDE
    assert document.reference == f"{centre['cis'].code}-CR-2026-001"
    assert document.valide_par == centre["chef"] and document.signataire == "Paul Chef"
    assert document.qualite_signataire == "Chef de centre"
    evenements = list(document.versions.values_list("numero", "evenement"))
    assert evenements == [(1, "soumission"), (2, "renvoi"), (3, "soumission"), (4, "signature")]
    assert services.integre(document) is True
    # Une modification hors circuit est détectée par l'empreinte.
    DocumentCIS.objects.filter(pk=document.pk).update(corps="<p>Falsifié</p>")
    document.refresh_from_db()
    assert services.integre(document) is False


def test_signature_fige_la_fusion_et_exige_les_valeurs(centre):
    document = _brouillon(
        centre,
        "convocation",
        auteur=centre["rh"],
        objet="Convocation {{agent.nom}}",
        corps="<p>{{agent.identite}}, présentez-vous.</p>",
        champs={"rendez_vous": "2026-12-15T09:00", "lieu": "CIS", "motif": "VMA"},
    )
    with pytest.raises(ValidationError, match="agent.nom"):
        services.valider(document, centre["rh"])
    document.agent_concerne = centre["agent"]
    services.enregistrer_brouillon(document, centre["rh"])
    document = services.valider(document, centre["rh"])  # le RH signe ses convocations
    assert document.objet == "Convocation DURAND" and "DURAND Léa" in document.corps
    assert "{{" not in document.corps


def test_retrait_par_l_auteur_et_suppression_du_seul_brouillon(centre):
    document = services.soumettre(_brouillon(centre), centre["garde"])
    with pytest.raises(ValidationError):
        services.supprimer_brouillon(document, centre["garde"])
    services.retirer(document, centre["garde"])
    document.refresh_from_db()
    assert document.etat == DocumentCIS.Etat.BROUILLON
    services.supprimer_brouillon(document, centre["garde"])
    assert not DocumentCIS.objects.filter(pk=document.pk).exists()


def test_circuit_a_l_ecran(client, centre):
    document = _brouillon(centre)
    connecter(client, centre["garde"])
    page = client.get(reverse("documents:document", args=[document.uid])).content.decode()
    assert "Soumettre à validation" in page and "Valider et signer" not in page
    client.post(reverse("documents:soumettre", args=[document.uid]))
    # Le chef de garde ne peut ni valider ni renvoyer : refus journalisé.
    assert client.post(reverse("documents:valider", args=[document.uid])).status_code == 403
    assert EvenementAudit.objects.filter(acteur=centre["garde"], action=EvenementAudit.Action.REFUS).exists()
    connecter(client, centre["chef"])
    index = client.get(reverse("documents:index") + f"?cis={centre['cis'].pk}").content.decode()
    assert "À valider et signer" in index and "Manœuvre ARI" in index
    page = client.get(reverse("documents:document", args=[document.uid])).content.decode()
    assert "Valider et signer" in page and "Renvoyer à l'auteur" in page
    client.post(reverse("documents:valider", args=[document.uid]), {"qualite": "Chef de centre"})
    document.refresh_from_db()
    assert document.etat == DocumentCIS.Etat.VALIDE
    page = client.get(reverse("documents:document", args=[document.uid])).content.decode()
    assert "Identique à la version signée" in page
    assert ">v2</a>" in page and ">v3</a>" not in page  # soumission puis signature
    version = client.get(reverse("documents:version", args=[document.uid, 2])).content.decode()
    assert "Validé et signé" in version and document.versions.get(numero=2).empreinte in version
    apercu = client.get(reverse("documents:apercu", args=[document.uid])).content.decode()
    assert "Signé électroniquement" in apercu and "PROJET" not in apercu
    # Le chef de garde diffuse ensuite le document signé.
    connecter(client, centre["garde"])
    reponse = client.post(reverse("documents:diffuser", args=[document.uid]), {"groupes": ["tous"]})
    assert reponse.status_code == 302
    document.refresh_from_db()
    assert document.etat == DocumentCIS.Etat.DIFFUSE


def test_valideur_d_un_autre_centre_refuse(centre):
    document = _brouillon(centre)
    services.soumettre(document, centre["garde"])
    assert not services.peut_valider(centre["autre_chef"], document)
    with pytest.raises(PermissionError):
        services.valider(document, centre["autre_chef"])


# --- Recherche et classement ---------------------------------------------------------------------


def test_recherche_sans_accents_et_classement(client, centre):
    classeur = Classeur.objects.create(cis=centre["cis"], nom="Formation")
    trouve = services.diffuser(
        _brouillon(centre, auteur=centre["chef"], objet="Manœuvre ÉCHELLE", corps="<p>Échelle à coulisse</p>"),
        [centre["sapeur"]],
        centre["chef"],
    )
    services.diffuser(_brouillon(centre, auteur=centre["chef"], objet="Autre"), [centre["sapeur"]], centre["chef"])
    services.classer(trouve, classeur, centre["chef"])
    assert [d.pk for d in services.documents_lisibles(centre["chef"], centre["cis"], recherche="echelle coulisse")] == [
        trouve.pk
    ]
    assert services.documents_lisibles(centre["chef"], centre["cis"], recherche="echelle absent") == []
    assert [d.pk for d in services.documents_lisibles(centre["chef"], centre["cis"], classeur_id=classeur.pk)] == [
        trouve.pk
    ]
    assert len(services.documents_lisibles(centre["chef"], centre["cis"], classeur_id="aucun")) == 1
    connecter(client, centre["sapeur"])
    page = client.get(reverse("documents:index") + f"?cis={centre['cis'].pk}&q=ÉCHELLE").content.decode()
    tableau = page.split('id="titre-documents"')[1]  # hors du bloc « À lire »
    assert trouve.reference in tableau and "Autre" not in tableau
    # Le classement change après la diffusion sans toucher à l'intégrité.
    connecter(client, centre["chef"])
    client.post(reverse("documents:classer", args=[trouve.uid]), {"classeur": ""})
    trouve.refresh_from_db()
    assert trouve.classeur is None and services.integre(trouve) is True
    autre_classeur = Classeur.objects.create(cis=centre["b"], nom="B")
    with pytest.raises(ValidationError):
        services.classer(trouve, autre_classeur, centre["chef"])


def test_classeurs_au_parametrage(client, centre):
    connecter(client, centre["chef"])
    url = reverse("parametrage:nouveau", args=["classeurs-documents"]) + f"?cis={centre['cis'].pk}"
    assert client.post(url, {"nom": "Notes 2026", "ordre": 1}).status_code == 302
    assert Classeur.objects.get(nom="Notes 2026").cis == centre["cis"]
    doublon = client.post(url, {"nom": "Notes 2026", "ordre": 2})
    assert doublon.status_code == 200 and Classeur.objects.count() == 1


# --- Pièces jointes ------------------------------------------------------------------------------


def _docx() -> bytes:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
    return tampon.getvalue()


def test_pieces_jointes_chiffrees_controlees_et_figees(centre):
    document = _brouillon(centre)
    piece = services.joindre(document, SimpleUploadedFile("../../Compte rendu.pdf", PDF), centre["garde"])
    assert piece.nom_fichier == "Compte rendu.pdf" and piece.type_mime == "application/pdf"
    assert PDF not in bytes(piece.contenu_chiffre)  # chiffrée au repos
    assert services.lire_piece(piece, centre["garde"]) == PDF
    services.joindre(document, SimpleUploadedFile("annexe.docx", _docx()), centre["garde"])
    for nom, contenu, motif in (
        ("page.html", b"<html></html>", "Format refusé"),
        ("image.svg", b"<svg/>", "Format refusé"),
        ("faux.pdf", b"MZ\x90\x00", "ne correspond pas"),
        ("faux.docx", b"PK\x03\x04pas une archive", "ne correspond pas"),
    ):
        with pytest.raises(ValidationError, match=motif):
            services.joindre(document, SimpleUploadedFile(nom, contenu), centre["garde"])
    services.soumettre(document, centre["garde"])
    document.refresh_from_db()
    with pytest.raises(ValidationError):
        services.joindre(document, SimpleUploadedFile("tard.pdf", PDF), centre["garde"])
    with pytest.raises(ValidationError):
        services.retirer_piece(piece, centre["garde"])
    signee = services.valider(document, centre["chef"])
    assert [p["nom"] for p in services.version_signee(signee).contenu["pieces"]] == ["Compte rendu.pdf", "annexe.docx"]
    # Une pièce altérée en base est refusée à la lecture.
    PieceJointe.objects.filter(pk=piece.pk).update(empreinte="0" * 64)
    piece.refresh_from_db()
    with pytest.raises(ValidationError, match="altérée"):
        services.lire_piece(piece, centre["chef"])


def test_piece_jointe_servie_seulement_aux_lecteurs(client, centre, fabrique):
    document = _brouillon(centre, "remarque", auteur=centre["chef"], champs={"concerne": "Agent"})
    document.agent_concerne = centre["agent"]
    services.enregistrer_brouillon(document, centre["chef"])
    piece = services.joindre(document, SimpleUploadedFile("constat.pdf", PDF), centre["chef"])
    document = services.diffuser(document, [], centre["chef"])
    url = reverse("documents:piece", args=[document.uid, piece.uid])
    connecter(client, centre["sapeur"])  # agent concerné, destinataire d'office
    reponse = client.get(url)
    assert reponse.status_code == 200 and reponse.content == PDF
    assert reponse["Content-Disposition"].startswith("attachment;")
    assert reponse["Cache-Control"] == "private, no-store" and reponse["X-Content-Type-Options"] == "nosniff"
    assert EvenementAudit.objects.filter(
        acteur=centre["sapeur"], action=EvenementAudit.Action.CONSULTATION, objet_id=str(piece.pk)
    ).exists()
    collegue = fabrique.utilisateur(Role.AGENT, cis=centre["cis"])
    fabrique.agent(centre["cis"], utilisateur=collegue)
    connecter(client, collegue)  # document confidentiel : un collègue ne le lit pas
    assert client.get(url).status_code == 403
    # Une pièce ne se télécharge pas par l'adresse d'un autre document.
    autre = services.diffuser(_brouillon(centre, auteur=centre["chef"]), [collegue], centre["chef"])
    assert client.get(reverse("documents:piece", args=[autre.uid, piece.uid])).status_code == 404


def test_pieces_a_l_ecran(client, centre):
    document = _brouillon(centre)
    connecter(client, centre["garde"])
    reponse = client.post(
        reverse("documents:joindre", args=[document.uid]), {"fichier": SimpleUploadedFile("plan.pdf", PDF)}
    )
    assert reponse.status_code == 302 and document.pieces.count() == 1
    piece = document.pieces.get()
    page = client.get(reverse("documents:document", args=[document.uid])).content.decode()
    assert "plan.pdf" in page and 'enctype="multipart/form-data"' in page
    client.post(reverse("documents:piece_retirer", args=[document.uid, piece.uid]))
    assert not document.pieces.exists()


def test_versions_reservees_aux_gestionnaires(client, centre):
    document = services.diffuser(_brouillon(centre, auteur=centre["chef"]), [centre["sapeur"]], centre["chef"])
    assert VersionDocument.objects.filter(document=document, evenement="signature").count() == 1
    connecter(client, centre["sapeur"])
    assert client.get(reverse("documents:document", args=[document.uid])).status_code == 200
    assert client.get(reverse("documents:version", args=[document.uid, 1])).status_code == 403
