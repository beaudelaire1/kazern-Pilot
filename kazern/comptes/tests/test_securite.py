import time
from datetime import date

import pytest
from django.contrib.sessions.models import Session
from django.core import mail
from django.urls import reverse

from kazern.comptes import totp
from kazern.comptes.models import AppareilTOTP, Habilitation, Invitation, Role, SessionActive
from kazern.comptes.perimetre import a_role, cis_accessibles, exige_double_authentification
from kazern.comptes.services import inviter
from kazern.organisation.models import CIS, SDIS, Groupement

pytestmark = pytest.mark.django_db
MDP = "un-mot-de-passe-solide"


@pytest.fixture
def organisation():
    sdis = SDIS.objects.create(code="973", nom="Guyane")
    nord = Groupement.objects.create(sdis=sdis, nom="Nord")
    sud = Groupement.objects.create(sdis=sdis, nom="Sud")
    return {
        "sdis": sdis,
        "a": CIS.objects.create(groupement=nord, code="A", nom="A"),
        "b": CIS.objects.create(groupement=nord, code="B", nom="B"),
        "c": CIS.objects.create(groupement=sud, code="C", nom="C"),
        "nord": nord,
    }


def test_totp_rfc6238_et_anti_rejeu():
    # Vecteur de test RFC 6238 (SHA-1, T=59 s) tronqué à 6 chiffres.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_courant(secret, 59) == "287082"
    pas = totp.verifier(secret, "287082", 0, instant=59)
    assert pas == 1
    assert totp.verifier(secret, "287082", pas, instant=59) is None


def test_perimetre_par_cis_groupement_sdis(django_user_model, organisation):
    u = django_user_model.objects.create_user("cg", password=MDP)
    Habilitation.objects.create(utilisateur=u, role=Role.CHEF_GARDE, cis=organisation["a"])
    Habilitation.objects.create(utilisateur=u, role=Role.GESTIONNAIRE_RH, groupement=organisation["nord"])
    assert cis_accessibles(u, [Role.CHEF_GARDE]) == {organisation["a"].id}
    assert cis_accessibles(u, [Role.AGENT]) == {organisation["a"].id}  # inclusion hiérarchique
    assert cis_accessibles(u, [Role.GESTIONNAIRE_RH]) == {organisation["a"].id, organisation["b"].id}
    assert not a_role(u, [Role.CHEF_CENTRE])
    assert a_role(u, [Role.CHEF_GARDE], organisation["a"].id)
    assert not a_role(u, [Role.CHEF_GARDE], organisation["c"].id)


def test_habilitation_expiree_ignoree(django_user_model, organisation):
    u = django_user_model.objects.create_user("ancien", password=MDP)
    Habilitation.objects.create(
        utilisateur=u, role=Role.CHEF_CENTRE, sdis=organisation["sdis"], debut=date(2020, 1, 1), fin=date(2021, 1, 1)
    )
    assert cis_accessibles(u) == set()


def test_role_sensible_impose_la_double_authentification(client, django_user_model, organisation):
    u = django_user_model.objects.create_user("chef", password=MDP)
    Habilitation.objects.create(utilisateur=u, role=Role.CHEF_CENTRE, cis=organisation["a"])
    assert exige_double_authentification(u)
    client.post(reverse("comptes:connexion"), {"username": "chef", "password": MDP})
    reponse = client.get(reverse("core:accueil"))
    assert reponse.status_code == 302
    assert reverse("comptes:double_authentification") in reponse["Location"]

    # Enrôlement : page avec QR code, puis code valide → accès.
    page = client.get(reverse("comptes:double_authentification"))
    assert b"<svg" in page.content
    appareil = AppareilTOTP.objects.get(utilisateur=u)
    reponse = client.post(reverse("comptes:double_authentification"), {"code": totp.code_courant(appareil.secret)})
    assert reponse.status_code == 302
    assert client.get(reverse("core:accueil")).status_code == 200
    appareil.refresh_from_db()
    assert appareil.est_actif


def test_qr_totp_redimensionnable_et_stable_au_rechargement(client, django_user_model, organisation):
    u = django_user_model.objects.create_user("chef2", password=MDP)
    Habilitation.objects.create(utilisateur=u, role=Role.CHEF_CENTRE, cis=organisation["a"])
    client.post(reverse("comptes:connexion"), {"username": "chef2", "password": MDP})
    page = client.get(reverse("comptes:double_authentification")).content.decode()
    # viewBox sans width/height figés : le CSS peut réduire le QR sans le rogner.
    assert "<svg viewBox=" in page and '<svg width="' not in page
    secret = AppareilTOTP.objects.get(utilisateur=u).secret
    # Sur le téléphone qui affiche la page, impossible de scanner : lien direct vers l'application.
    assert 'href="otpauth://totp/' in page and f"secret={secret}" in page
    # Recharger la page après le scan ne doit pas changer le secret déjà enregistré par l'application.
    client.get(reverse("comptes:double_authentification"))
    assert AppareilTOTP.objects.get(utilisateur=u).secret == secret
    reponse = client.post(reverse("comptes:double_authentification"), {"code": totp.code_courant(secret)})
    assert reponse.status_code == 302


def test_secret_totp_chiffre_en_base(django_user_model):
    from django.db import connection

    u = django_user_model.objects.create_user("x", password=MDP)
    AppareilTOTP.objects.create(utilisateur=u, secret="JBSWY3DPEHPK3PXP")
    with connection.cursor() as curseur:
        curseur.execute("SELECT secret FROM comptes_appareiltotp")
        brut = curseur.fetchone()[0]
    assert "JBSWY3DPEHPK3PXP" not in brut and brut.startswith("kp1:")


def test_code_totp_faux_refuse(client, django_user_model):
    u = django_user_model.objects.create_user("y", password=MDP)
    AppareilTOTP.objects.create(utilisateur=u, secret=totp.nouveau_secret(), confirme_le="2026-01-01T00:00Z")
    client.post(reverse("comptes:connexion"), {"username": "y", "password": MDP})
    reponse = client.post(reverse("comptes:double_authentification"), {"code": "000000"})
    assert "Code incorrect" in reponse.content.decode()
    assert client.get(reverse("core:accueil")).status_code == 302


def test_liste_et_deconnexion_a_distance(client, django_user_model):
    u = django_user_model.objects.create_user("agent", password=MDP)
    autre = type(client)()
    autre.post(reverse("comptes:connexion"), {"username": "agent", "password": MDP}, HTTP_USER_AGENT="Firefox Android")
    client.post(reverse("comptes:connexion"), {"username": "agent", "password": MDP})
    assert SessionActive.objects.filter(utilisateur=u).count() == 2
    distante = SessionActive.objects.get(appareil="Firefox — Android")
    assert "Firefox — Android" in client.get(reverse("comptes:securite")).content.decode()
    client.post(reverse("comptes:revoquer_session", args=[distante.pk]))
    assert not Session.objects.filter(session_key=distante.cle_session).exists()
    assert autre.get(reverse("core:accueil")).status_code == 302


def test_invitation_a_usage_unique(client, django_user_model):
    u = django_user_model.objects.create_user("recrue", email="n@example.org", is_active=False)
    u.set_unusable_password()
    u.save()
    lien = inviter(u)
    assert len(mail.outbox) == 1 and lien in mail.outbox[0].body
    chemin = lien.split("://", 1)[1].split("/", 1)[1]
    reponse = client.post("/" + chemin, {"mot_de_passe": "Caserne-Kourou-2026", "confirmation": "Caserne-Kourou-2026"})
    assert reponse.status_code == 302
    u.refresh_from_db()
    assert u.is_active and u.check_password("Caserne-Kourou-2026")
    # Rejeu : page neutre, aucune donnée.
    deuxieme = type(client)().get("/" + chemin)
    assert deuxieme.status_code == 410
    assert "recrue" not in deuxieme.content.decode()


def test_invitation_expiree(client, django_user_model):
    u = django_user_model.objects.create_user("tard", email="t@example.org", is_active=False)
    invitation, jeton = Invitation.creer(u)
    Invitation.objects.filter(pk=invitation.pk).update(expire_le="2000-01-01T00:00Z")
    assert client.get(reverse("comptes:invitation", args=[jeton])).status_code == 410


def test_horloge_reelle_coherente():
    assert totp.verifier("JBSWY3DPEHPK3PXP", totp.code_courant("JBSWY3DPEHPK3PXP"), 0) is not None
    assert int(time.time()) > 0
