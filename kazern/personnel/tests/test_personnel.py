from datetime import date, timedelta

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.competences.eligibilite import Exigence
from kazern.competences.selectors import evaluer_agent
from kazern.comptes.models import Role
from kazern.notifications.models import Notification
from kazern.personnel import services, tasks
from kazern.personnel.models import Aptitude, Document, Engagement

pytestmark = pytest.mark.django_db


def test_etancheite_entre_cis(client, fabrique, org):
    """Spec 22.2 : utilisateur du CIS A appelant l'URL d'un agent du CIS B → 403, tentative journalisée."""
    chef_a = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent_b = fabrique.agent(org["b"])
    connecter(client, chef_a)
    reponse = client.get(reverse("personnel:fiche", args=[agent_b.uid]))
    assert reponse.status_code == 403
    assert EvenementAudit.objects.filter(action="refus", acteur=chef_a).exists()
    assert agent_b.nom not in client.get(reverse("personnel:annuaire")).content.decode()


@pytest.mark.parametrize("vue", ["modifier", "aptitude", "deposer_document"])
def test_matrice_roles_sur_les_vues_de_gestion(client, fabrique, org, vue):
    """Spec 22.1 : un agent simple ne peut pas gérer la fiche d'un collègue du même CIS."""
    simple = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    collegue = fabrique.agent(org["a"])
    connecter(client, simple)
    assert client.get(reverse(f"personnel:{vue}", args=[collegue.uid])).status_code == 403


def test_coordonnees_masquees_pour_un_agent(client, fabrique, org):
    simple = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    collegue = fabrique.agent(org["a"], telephone="0694 11 22 33")
    connecter(client, simple)
    contenu = client.get(reverse("personnel:fiche", args=[collegue.uid])).content.decode()
    assert "0694 11 22 33" not in contenu and "Coordonnées masquées" in contenu
    chef = fabrique.utilisateur(Role.CHEF_GARDE, cis=org["a"])
    connecter(client, chef)
    assert "0694 11 22 33" in client.get(reverse("personnel:fiche", args=[collegue.uid])).content.decode()


def test_creation_agent_avec_invitation(client, fabrique, org, django_capture_on_commit_callbacks):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    connecter(client, rh)
    with django_capture_on_commit_callbacks(execute=True):
        reponse = client.post(
            reverse("personnel:nouveau"),
            {
                "matricule": "9731234",
                "nom": "Nouveau",
                "prenom": "Agent",
                "statut": "spv",
                "actif": "on",
                "cis": org["a"].pk,
                "email_compte": "nouveau@example.org",
            },
        )
    assert reponse.status_code == 302
    assert len(mail.outbox) == 1 and "nouveau@example.org" in mail.outbox[0].to
    assert EvenementAudit.objects.filter(action="creation", objet_type="personnel.agent").exists()


def test_aptitude_reservee_au_referent_et_chiffree(fabrique, org):
    from django.db import connection

    agent = fabrique.agent(org["a"])
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    with pytest.raises(PermissionError):
        services.saisir_aptitude(agent, rh, statut="apte", decide_le=date(2026, 1, 1))
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    services.saisir_aptitude(
        agent, referent, statut="apte_restrictions", decide_le=date(2026, 1, 1), fonctions_interdites=["conducteur"]
    )
    with connection.cursor() as curseur:
        curseur.execute("SELECT statut, fonctions_interdites FROM personnel_aptitude")
        statut, fonctions = curseur.fetchone()
    assert "apte" not in statut and "conducteur" not in fonctions
    assert Aptitude.objects.get().fonctions_interdites == ["conducteur"]


def test_document_chiffre_et_consultation_journalisee(client, fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    agent = fabrique.agent(org["a"])
    connecter(client, rh)
    fichier = SimpleUploadedFile("arrete.pdf", b"%PDF-1.4 contenu confidentiel", content_type="application/pdf")
    reponse = client.post(
        reverse("personnel:deposer_document", args=[agent.uid]),
        {"type": "arrete", "titre": "Arrêté", "fichier": fichier},
    )
    assert reponse.status_code == 302
    document = Document.objects.get()
    assert b"confidentiel" not in bytes(document.contenu_chiffre)
    telechargement = client.get(reverse("personnel:document", args=[agent.uid, document.pk]))
    assert telechargement.content == b"%PDF-1.4 contenu confidentiel"
    assert EvenementAudit.objects.filter(action="consultation", objet_type="personnel.document").exists()


def test_document_format_refuse(client, fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    agent = fabrique.agent(org["a"])
    connecter(client, rh)
    fichier = SimpleUploadedFile("script.html", b"<script>", content_type="text/html")
    reponse = client.post(
        reverse("personnel:deposer_document", args=[agent.uid]), {"type": "autre", "titre": "X", "fichier": fichier}
    )
    assert "Format refusé" in reponse.content.decode()


def test_desactivation_automatique_en_fin_d_engagement(fabrique, org, django_user_model):
    compte = django_user_model.objects.create_user("sortant", password="x")
    agent = fabrique.agent(org["a"], utilisateur=compte, date_sortie=timezone.localdate() - timedelta(days=1))
    assert services.desactiver_sortants() == 1
    agent.refresh_from_db()
    compte.refresh_from_db()
    assert not agent.actif and not compte.is_active


def test_alertes_echeances_par_palier_sans_doublon(fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"], email="rh@example.org")
    agent = fabrique.agent(org["a"])
    Engagement.objects.create(agent=agent, debut=date(2021, 1, 1), fin=timezone.localdate() + timedelta(days=25))
    tasks.alerter_echeances()
    tasks.alerter_echeances()
    notifications = Notification.objects.filter(destinataire=rh)
    assert notifications.count() == 1
    assert "30 jours" in notifications.get().titre


def test_absence_rend_ineligible(fabrique, org, django_user_model):
    from kazern.personnel.models import Absence, MotifAbsence

    agent = fabrique.agent(org["a"])
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    services.saisir_aptitude(agent, referent, statut="apte", decide_le=date(2020, 1, 1))
    debut = timezone.now() + timedelta(days=2)
    assert evaluer_agent(agent, Exigence("Libre"), debut, debut + timedelta(hours=12)).eligible
    Absence.objects.create(agent=agent, motif=MotifAbsence.objects.first(), debut=debut, fin=debut + timedelta(days=1))
    verdict = evaluer_agent(agent, Exigence("Libre"), debut, debut + timedelta(hours=12))
    assert not verdict.eligible and verdict.motifs[0].startswith("indisponible")


def test_mes_donnees_et_rectification(client, fabrique, org, django_user_model):
    compte = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    agent = fabrique.agent(org["a"], utilisateur=compte)
    connecter(client, compte)
    client.post(reverse("personnel:mes_donnees"), {"message": "Mon grade est faux"})
    assert agent.demandes_rectification.count() == 1
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    connecter(client, rh)
    assert "Mon grade est faux" in client.get(reverse("personnel:demandes")).content.decode()


def test_pages_principales_repondent(client, fabrique, org):
    rh = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent = fabrique.agent(org["a"])
    connecter(client, rh)
    for url in [
        reverse("personnel:annuaire"),
        reverse("personnel:echeances"),
        reverse("competences:referentiel"),
        reverse("competences:conformite"),
        reverse("competences:eligibilite"),
        reverse("personnel:fiche", args=[agent.uid]),
        reverse("notifications:liste"),
        reverse("personnel:ajouter", args=[agent.uid, "competence"]),
        reverse("personnel:ajouter", args=[agent.uid, "absence"]),
    ]:
        assert client.get(url).status_code == 200, url
    assert client.get(reverse("personnel:annuaire"), {"q": agent.nom}, HTTP_HX_REQUEST="true").status_code == 200


def test_annuaire_en_cartes(client, fabrique, org):
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent = fabrique.agent(org["a"], prenom="Lou", nom="Lacroix")
    connecter(client, chef)
    page = client.get(reverse("personnel:annuaire")).content.decode()
    assert 'class="grille-agents"' in page and "carte-agent" in page
    assert "LACROIX" in page and reverse("personnel:fiche", args=[agent.uid]) in page
    assert "Voir la fiche" in page
    # La recherche (htmx) renvoie les mêmes cartes.
    partiel = client.get(reverse("personnel:annuaire"), {"q": "Lacroix"}, HTTP_HX_REQUEST="true").content.decode()
    assert "carte-agent" in partiel and "<html" not in partiel


def test_fiche_pdf_memes_droits_et_journalisee(client, fabrique, org):
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    agent = fabrique.agent(org["a"], telephone="0694 99 88 77")
    Aptitude.objects.create(
        agent=agent,
        statut="apte_restrictions",
        decide_le=date(2026, 1, 1),
        fonctions_interdites=["Conduite"],
        saisi_par=rh,
    )
    connecter(client, rh)
    reponse = client.get(reverse("personnel:fiche_pdf", args=[agent.uid]))
    assert reponse.status_code == 200 and reponse.content.startswith(b"%PDF-")
    assert EvenementAudit.objects.filter(action="export", acteur=rh).exists()
    # Le gabarit du PDF suit les mêmes règles que la fiche : pas de restrictions médicales pour les RH.
    from django.template.loader import render_to_string
    from django.test import RequestFactory

    from kazern.personnel.views import _contexte_fiche

    requete = RequestFactory().get("/")
    requete.user = rh
    html = render_to_string("personnel/fiche_pdf.html", _contexte_fiche(requete, agent))
    assert "0694 99 88 77" in html and "Conduite" not in html


def test_fiche_pdf_hors_perimetre_refusee(client, fabrique, org):
    chef_a = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent_b = fabrique.agent(org["b"])
    connecter(client, chef_a)
    assert client.get(reverse("personnel:fiche_pdf", args=[agent_b.uid])).status_code == 403
