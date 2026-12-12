import pytest

from kazern.core import chiffrement

CLE_TEST = "q3Y6YbUlF0Hq0Jm3cT5mY2rXz9Xh8tJ0q8nX7vYc2kE="
MDP = "un-mot-de-passe-solide"


@pytest.fixture(autouse=True)
def _reglages_de_test(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.SECURE_SSL_REDIRECT = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.KAZERN_CLES_CHIFFREMENT = [CLE_TEST]
    chiffrement._fernet.cache_clear()


@pytest.fixture
def org(db):
    """Un SDIS, deux CIS (A et B) dans deux groupements, référentiels chargés."""
    from kazern.organisation import referentiels
    from kazern.organisation.models import CIS, SDIS, Groupement

    sdis = SDIS.objects.create(code="973", nom="Guyane")
    ref = referentiels.charger(sdis)
    nord = Groupement.objects.create(sdis=sdis, nom="Nord")
    sud = Groupement.objects.create(sdis=sdis, nom="Sud")
    return {
        "sdis": sdis,
        "a": CIS.objects.create(groupement=nord, code="A", nom="Centre A"),
        "b": CIS.objects.create(groupement=sud, code="B", nom="Centre B"),
        **ref,
    }


@pytest.fixture
def fabrique(org, django_user_model):
    """Fabrique d'utilisateurs habilités et d'agents affectés."""
    from datetime import date

    from kazern.comptes.models import Habilitation
    from kazern.personnel.models import AffectationCIS, Agent

    class Fabrique:
        compteur = 0

        def utilisateur(self, role, cis=None, sdis=None, **champs):
            self.compteur += 1
            u = django_user_model.objects.create_user(f"u{self.compteur}", password=MDP, **champs)
            Habilitation.objects.create(utilisateur=u, role=role, cis=cis, sdis=sdis)
            return u

        def agent(self, cis, utilisateur=None, **champs):
            self.compteur += 1
            valeurs = {
                "matricule": f"M{self.compteur}",
                "nom": f"Nom{self.compteur}",
                "prenom": "Test",
                "statut": "spv",
            }
            valeurs.update(champs)
            agent = Agent.objects.create(sdis=org["sdis"], utilisateur=utilisateur, **valeurs)
            AffectationCIS.objects.create(agent=agent, cis=cis, principale=True, debut=date(2020, 1, 1))
            return agent

    return Fabrique()


def connecter(client, utilisateur):
    """Connexion de test, double authentification déjà validée."""
    client.force_login(utilisateur)
    session = client.session
    session["kp_2fa"] = True
    session.save()
    return client


def envoyer_saisie(client, donnees, compte=None):
    """Envoi d'une fiche comme le fait hors-ligne.js : avec le compte qui l'a signée (T40)."""
    import json

    from django.contrib.auth import get_user
    from django.urls import reverse

    from kazern.comptes.hors_ligne import ENTETE_COMPTE, compte_de

    return client.post(
        reverse("verifications:synchro"),
        json.dumps(donnees),
        content_type="application/json",
        headers={ENTETE_COMPTE: compte_de(compte or get_user(client))},
    )


# --- Horloge des tests (ADR-11, RNF-14) -------------------------------------------------------
# Le code lit l'heure par `django.utils.timezone.now()` ; `localtime()` et `localdate()` en découlent.
# On décale cette horloge plutôt que de la figer : le temps continue de s'écouler pendant le test.


def _decaler_horloge(monkeypatch, instant):
    from datetime import datetime

    from django.utils import timezone

    from kazern.core.temps import fuseau

    if isinstance(instant, str):
        instant = datetime.fromisoformat(instant)
    if timezone.is_naive(instant):
        instant = instant.replace(tzinfo=fuseau())
    reelle = _HORLOGE_REELLE
    ecart = instant - reelle()
    monkeypatch.setattr(timezone, "now", lambda: reelle() + ecart)
    return instant


def _horloge_reelle():
    from django.utils import timezone

    return timezone.now


_HORLOGE_REELLE = _horloge_reelle()


@pytest.fixture(autouse=True)
def _heure_simulee(monkeypatch):
    """`KAZERN_HEURE_TEST=2026-12-12T00:30` rejoue toute la suite à cette heure murale du CIS."""
    import os

    valeur = os.environ.get("KAZERN_HEURE_TEST")
    if valeur:
        _decaler_horloge(monkeypatch, valeur)


@pytest.fixture
def horloge(monkeypatch):
    """`horloge(datetime(...))` place l'horloge à cet instant (heure murale du CIS si naïf)."""
    return lambda instant: _decaler_horloge(monkeypatch, instant)
