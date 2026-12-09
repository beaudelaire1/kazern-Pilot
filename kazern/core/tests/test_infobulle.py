"""Textes d'aide : en infobulle (survol, focus, toucher), reliés au champ par aria-describedby."""

from django import forms
from django.template.loader import render_to_string


class Formulaire(forms.Form):
    matricule = forms.CharField(label="Matricule", help_text="Sept chiffres, sans espace.")
    nom = forms.CharField(label="Nom")


def test_champ_avec_aide_rend_une_infobulle_reliee_au_champ():
    html = render_to_string("partials/formulaire.html", {"formulaire": Formulaire()})
    # Le champ décrit par le texte d'aide, porté par l'infobulle (role=tooltip).
    assert 'aria-describedby="id_matricule_helptext"' in html
    assert 'role="tooltip" id="id_matricule_helptext">Sept chiffres, sans espace.</span>' in html
    assert 'class="infobulle-bouton"' in html and 'aria-label="Aide : Matricule"' in html
    assert 'aria-expanded="false"' in html
    # Plus aucun texte d'aide affiché en permanence sous le champ.
    assert "champ-aide" not in html


def test_champ_sans_aide_sans_infobulle():
    html = render_to_string("partials/champ.html", {"champ": Formulaire()["nom"]})
    assert "infobulle" not in html


def test_aucun_style_en_ligne_dans_l_infobulle():
    html = render_to_string("partials/formulaire.html", {"formulaire": Formulaire()})
    assert "style=" not in html
