"""Moteur de notifications (spec 14) : préférences, silence, repli SMS, plafond, Web Push."""

import base64
import json
from datetime import time, timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.notifications import canaux, services
from kazern.notifications.models import AbonnementPush, Canal, Envoi, Notification, Preferences
from kazern.organisation.models import Parametre


def _b64(octets):
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode()


@pytest.fixture(autouse=True)
def _executer_on_commit(monkeypatch):
    """Les envois partent après validation de la transaction : dans les tests, tout de suite."""
    monkeypatch.setattr(services.transaction, "on_commit", lambda fonction, **options: fonction())


@pytest.fixture
def agent_joignable(org, fabrique):
    u = fabrique.utilisateur(Role.AGENT, cis=org["a"], email="agent@example.org")
    fabrique.agent(org["a"], utilisateur=u, telephone="0694 12 34 56")
    canaux.SMSConsole.envoyes.clear()
    return u


def _abonner(utilisateur):
    return AbonnementPush.objects.create(
        utilisateur=utilisateur, endpoint="https://push.example.org/abc", p256dh="x", auth="y"
    )


def test_numero_guyane_normalise():
    assert canaux.normaliser_numero("0694 12 34 56") == "+594694123456"
    assert canaux.normaliser_numero("+33 6 12 34 56 78") == "+33612345678"


def test_sms_direct_sans_push(agent_joignable, org):
    services.notifier([agent_joignable], "Garde", "Texte", categorie="test", sms="Confirmez", cis=org["a"])
    envoi = Envoi.objects.get(canal=Canal.SMS)
    assert envoi.statut == Envoi.Statut.ENVOYE
    assert canaux.SMSConsole.envoyes == [("+594694123456", "Confirmez")]


def test_repli_sms_seulement_si_push_non_lu(agent_joignable, org, monkeypatch):
    monkeypatch.setattr(services, "envoyer_push", lambda *a, **k: 201)
    _abonner(agent_joignable)
    [n] = services.notifier([agent_joignable], "Garde", "Texte", categorie="test", sms="Confirmez", cis=org["a"])
    sms = Envoi.objects.get(canal=Canal.SMS)
    assert sms.statut == Envoi.Statut.EN_ATTENTE
    assert sms.prevu_le > timezone.now() + timedelta(minutes=10)
    assert Envoi.objects.get(canal=Canal.PUSH).statut == Envoi.Statut.ENVOYE
    services.traiter_envois_differes(timezone.now() + timedelta(minutes=20))
    sms.refresh_from_db()
    assert sms.statut == Envoi.Statut.ENVOYE  # non lue → repli SMS
    [n2] = services.notifier([agent_joignable], "Garde 2", "Texte", categorie="test", sms="Encore", cis=org["a"])
    services.marquer_lue(agent_joignable, n2.pk)
    services.traiter_envois_differes(timezone.now() + timedelta(minutes=20))
    assert Envoi.objects.get(notification=n2, canal=Canal.SMS).statut == Envoi.Statut.IGNORE


def test_echec_push_declenche_le_sms(agent_joignable, org, monkeypatch):
    def echoue(*args, **kwargs):
        raise canaux.ErreurEnvoi("HTTP 410", definitif=True)

    monkeypatch.setattr(services, "envoyer_push", echoue)
    _abonner(agent_joignable)
    services.notifier([agent_joignable], "Garde", "Texte", categorie="test", sms="Confirmez", cis=org["a"])
    services.traiter_envois_differes()
    assert Envoi.objects.get(canal=Canal.SMS).statut == Envoi.Statut.ENVOYE
    assert not AbonnementPush.objects.exists()  # abonnement expiré oublié


def test_plage_de_silence_sauf_critique(agent_joignable, org):
    maintenant = timezone.localtime()
    Preferences.objects.create(
        utilisateur=agent_joignable,
        silence_debut=(maintenant - timedelta(hours=1)).time(),
        silence_fin=(maintenant + timedelta(hours=2)).time(),
    )
    services.notifier([agent_joignable], "Info", "Texte", categorie="test", sms="Info", cis=org["a"])
    differe = Envoi.objects.get(canal=Canal.SMS)
    assert differe.statut == Envoi.Statut.EN_ATTENTE and differe.prevu_le > timezone.now()
    services.notifier([agent_joignable], "Alerte", "Texte", categorie="test", sms="Urgent", critique=True, cis=org["a"])
    assert Envoi.objects.filter(canal=Canal.SMS, statut=Envoi.Statut.ENVOYE).count() == 1


def test_preferences_en_silence_traverse_minuit():
    prefs = Preferences(silence_debut=time(22), silence_fin=time(7))
    assert prefs.en_silence(time(23)) and prefs.en_silence(time(6, 59)) and not prefs.en_silence(time(12))


def test_plafond_sms_par_centre(agent_joignable, org, fabrique):
    Parametre.objects.create(
        sdis=org["sdis"], cis=org["a"], cle="sms.plafond_mensuel", valeur=1, date_effet="2020-01-01"
    )
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    services.notifier([agent_joignable], "Un", "Texte", categorie="test", sms="Un", cis=org["a"])
    services.notifier([agent_joignable], "Deux", "Texte", categorie="test", sms="Deux", cis=org["a"])
    statuts = list(Envoi.objects.filter(canal=Canal.SMS).order_by("pk").values_list("statut", flat=True))
    assert statuts == [Envoi.Statut.ENVOYE, Envoi.Statut.IGNORE]
    assert Notification.objects.filter(destinataire=chef, titre="Plafond SMS atteint").count() == 1
    services.notifier([agent_joignable], "Critique", "Texte", categorie="test", sms="Crit", critique=True, cis=org["a"])
    assert Envoi.objects.filter(canal=Canal.SMS, statut=Envoi.Statut.ENVOYE).count() == 2


def test_chiffrement_web_push_rfc8291():
    """Le corps chiffré se déchiffre avec la clé privée du navigateur (vecteur maison aller-retour)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    navigateur = ec.generate_private_key(ec.SECP256R1())
    ua_public = navigateur.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    auth = b"0123456789abcdef"
    corps = canaux.chiffrer_push(b'{"titre":"Test"}', _b64(ua_public), _b64(auth))
    sel, idlen = corps[:16], corps[20]
    as_public = corps[21 : 21 + idlen]
    chiffre = corps[21 + idlen :]
    secret = navigateur.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = canaux._hkdf(auth, secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = canaux._hkdf(sel, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = canaux._hkdf(sel, ikm, b"Content-Encoding: nonce\x00", 12)
    assert AESGCM(cek).decrypt(nonce, chiffre, None) == b'{"titre":"Test"}\x02'


def test_jeton_vapid_signe(settings):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    cle = ec.generate_private_key(ec.SECP256R1())
    settings.KAZERN_VAPID_PRIVEE = _b64(cle.private_numbers().private_value.to_bytes(32, "big"))
    jeton = canaux.jeton_vapid("https://fcm.googleapis.com/fcm/send/abc")
    entete, corps, signature = jeton.split(".")
    revendications = json.loads(base64.urlsafe_b64decode(corps + "=="))
    assert revendications["aud"] == "https://fcm.googleapis.com"
    brute = base64.urlsafe_b64decode(signature + "==")
    der = encode_dss_signature(int.from_bytes(brute[:32], "big"), int.from_bytes(brute[32:], "big"))
    cle.public_key().verify(der, f"{entete}.{corps}".encode(), ec.ECDSA(hashes.SHA256()))
    assert canaux.cle_publique_vapid()


def test_pages_preferences_et_abonnement(client, agent_joignable):
    connecter(client, agent_joignable)
    assert client.get(reverse("notifications:preferences")).status_code == 200
    reponse = client.post(
        reverse("notifications:preferences"),
        {"push": "on", "email": "on", "silence_debut": "22:00", "silence_fin": "07:00"},
    )
    assert reponse.status_code == 302
    assert Preferences.objects.get(utilisateur=agent_joignable).sms is False
    abonnement = {"endpoint": "https://push.example.org/xyz", "keys": {"p256dh": "cle", "auth": "secret"}}
    assert (
        client.post(
            reverse("notifications:abonner_push"), json.dumps(abonnement), content_type="application/json"
        ).status_code
        == 200
    )
    assert (
        client.post(
            reverse("notifications:abonner_push"),
            json.dumps({"endpoint": "http://pas-sur", "keys": {"p256dh": "a", "auth": "b"}}),
            content_type="application/json",
        ).status_code
        == 400
    )
    assert AbonnementPush.objects.filter(utilisateur=agent_joignable).count() == 1


def test_sms_console_ne_journalise_ni_lien_ni_numero(caplog):
    """T95 / RF-27 (CA-27b) : la console masque les liens signés et les numéros."""
    import logging

    with caplog.at_level(logging.INFO):
        canaux.SMSConsole().envoyer("+594694123456", "Confirmez : https://kazern.example/c/abc.def-123 merci")
    journal = caplog.text
    assert "abc.def-123" not in journal and "https://" not in journal and "[lien masqué]" in journal
    assert "694123456" not in journal and journal.count("*") >= 10 and "56" in journal
