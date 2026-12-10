import re
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from kazern.core import charte, env
from kazern.core.middleware import POLITIQUE_CSP


@pytest.mark.django_db
def test_sonde_sante_repond_sans_controle_d_hote(client):
    reponse = client.get("/sante/", HTTP_HOST="hote-inconnu.invalid")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_accueil_exige_une_connexion(client):
    reponse = client.get(reverse("core:accueil"))
    assert reponse.status_code == 302
    assert reverse("comptes:connexion") in reponse["Location"]


@pytest.mark.django_db
def test_accueil_affiche_le_tableau_de_bord(client, django_user_model):
    utilisateur = django_user_model.objects.create_user("agent", password="un-mot-de-passe-solide")
    client.force_login(utilisateur)
    reponse = client.get(reverse("core:accueil"))
    assert reponse.status_code == 200
    assert "Tableau de bord" in reponse.content.decode()


def test_en_tetes_de_securite_et_correlation(client):
    reponse = client.get(reverse("comptes:connexion"))
    assert reponse["Content-Security-Policy"] == POLITIQUE_CSP
    assert "'unsafe-inline'" not in POLITIQUE_CSP
    assert reponse["X-Frame-Options"] == "DENY"
    # Rien n'est à indexer, pas même la page de connexion.
    assert reponse["X-Robots-Tag"] == "noindex, nofollow"
    assert '<meta name="robots" content="noindex, nofollow">' in reponse.content.decode()
    assert re.fullmatch(r"[0-9a-f]{16}", reponse["X-Request-ID"])


def test_aucun_script_ni_style_en_ligne(client):
    """La CSP stricte interdit le code en ligne : on le vérifie dans le rendu."""
    contenu = client.get(reverse("comptes:connexion")).content.decode()
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", contenu) is None
    assert "<style" not in contenu
    assert re.search(r"\sstyle=", contenu) is None
    assert re.search(r"\son[a-z]+=", contenu) is None


@pytest.mark.django_db
def test_changement_de_theme_par_htmx(client):
    reponse = client.post(reverse("core:theme"), {"theme": "sombre"}, HTTP_HX_REQUEST="true")
    assert reponse.status_code == 204
    assert reponse.cookies["kp_theme"].value == "sombre"
    assert "kp:theme" in reponse["HX-Trigger"]


def test_changement_de_theme_refuse_une_redirection_externe(client):
    reponse = client.post(reverse("core:theme"), {"theme": "clair", "next": "https://exemple.invalid/"})
    assert reponse["Location"] == "/"


def test_manifeste_et_service_worker(client):
    manifeste = client.get("/manifest.webmanifest").json()
    assert manifeste["display"] == "standalone"
    sw = client.get("/sw.js")
    assert sw["Content-Type"] == "application/javascript"
    assert b"/hors-ligne/" in sw.content


def test_fuseau_horaire_et_utc():
    assert settings.USE_TZ is True
    assert settings.TIME_ZONE == "America/Cayenne"


def test_lecture_url_postgres():
    reglage = env.base_de_donnees("postgres://kp:m%40dp@db:5432/kazern?sslmode=require")
    assert reglage["ENGINE"] == "django.db.backends.postgresql"
    assert (reglage["USER"], reglage["PASSWORD"], reglage["HOST"], reglage["PORT"]) == ("kp", "m@dp", "db", "5432")
    assert reglage["OPTIONS"] == {"sslmode": "require"}


@pytest.mark.parametrize(("texte", "fond", "minimum"), charte.COUPLES_CLAIR + charte.COUPLES_SOMBRE)
def test_contrastes_de_la_charte(texte, fond, minimum):
    """Spec 19.5 : test automatisé des contrastes, en clair et en sombre."""
    assert charte.contraste(texte, fond) >= minimum


def test_feuille_de_style_alignee_sur_la_charte():
    source = (Path(settings.BASE_DIR) / "assets" / "kazern.css").read_text(encoding="utf-8")
    for jeton, valeur in charte.COULEURS.items():
        assert f"--color-{jeton}: {valeur};" in source, jeton


def test_le_cache_du_service_worker_change_avec_la_css(client, monkeypatch):
    """La coquille en cache porte l'empreinte du contenu : une CSS modifiée n'est jamais servie périmée."""
    import re

    from kazern.core import views

    nom = re.search(rb'const CACHE = "([^"]+)"', client.get("/sw.js").content).group(1)
    monkeypatch.setattr(views, "empreinte_coquille", lambda: "autre")
    assert re.search(rb'const CACHE = "([^"]+)"', client.get("/sw.js").content).group(1) != nom
