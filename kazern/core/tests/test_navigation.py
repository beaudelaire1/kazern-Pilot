"""Volet latéral : l'entrée active reste surlignée dans les sous-pages, Vérifications passe par Engins."""

import pytest
from django.test import RequestFactory
from django.urls import resolve, reverse

from kazern.core.context_processors import module_actif
from kazern.core.navigation import MODULES


def _actif(chemin):
    requete = RequestFactory().get(chemin)
    requete.resolver_match = resolve(chemin)
    return module_actif(MODULES, requete)


def test_la_fiche_d_un_agent_surligne_personnel():
    import uuid

    assert _actif(reverse("personnel:fiche", args=[uuid.uuid4()])) == "personnel:annuaire"


def test_les_pages_de_verification_surlignent_engins_et_materiel():
    assert _actif(reverse("verifications:a_faire")) == "materiel:parc"
    assert _actif(reverse("verifications:choisir_engin")) == "materiel:parc"


def test_page_exacte_et_racine():
    assert _actif(reverse("personnel:mes_competences")) == "personnel:mes_competences"
    assert _actif(reverse("core:accueil")) == "core:accueil"
    # Une sous-page du module RH relève des Ressources humaines, pas du tableau de bord.
    assert _actif(reverse("rh:visites")) == "rh:tableau"


def test_verifications_n_est_plus_dans_le_volet():
    assert all(not (m.url or "").startswith("verifications:") for m in MODULES)


@pytest.mark.django_db
def test_bouton_menu_accessible(client, django_user_model):
    from conftest import connecter

    connecter(client, django_user_model.objects.create_user("nav", password="Mot-de-passe-1234"))
    page = client.get(reverse("core:accueil")).content.decode()
    assert 'aria-controls="navigation"' in page and 'aria-expanded="false"' in page
    assert 'aria-label="Afficher la navigation"' in page


def test_chaque_module_a_sa_propre_icone_presente_dans_le_sprite():
    from pathlib import Path

    from django.conf import settings

    sprite = (Path(settings.BASE_DIR) / "templates/partials/icones.html").read_text(encoding="utf-8")
    icones = [m.icone for m in MODULES]
    assert len(icones) == len(set(icones)), "deux entrées du volet partagent une icône"
    for icone in icones:
        assert f'id="i-{icone}"' in sprite, icone


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["referent_aptitude", "referent_formation", "gestionnaire_rh"])
def test_aucune_entree_de_menu_ne_redirige(client, fabrique, org, role):
    """T106 (A32) : pour le profil qui la voit, chaque entrée du menu ouvre une page (200), sans redirection."""
    from conftest import connecter
    from kazern.core.navigation import modules_pour

    utilisateur = fabrique.utilisateur(role, cis=org["a"])
    connecter(client, utilisateur)
    urls = [m.url for m in modules_pour(utilisateur) if m.url]
    assert len(urls) == len(set(urls))
    for url in urls:
        assert client.get(reverse(url)).status_code == 200, url
