"""T92 (RF-25, CA-25a) : aucune valeur par défaut n'est appliquée sans figurer dans l'inventaire."""

import re
from pathlib import Path

import pytest

from kazern.organisation.valeurs_par_defaut import INVENTAIRE, NON_VALIDEE, PORTEUR, defaut
from kazern.planning.regles import DEFAUTS

RACINE = Path(__file__).resolve().parents[2]
LECTURE = re.compile(r"valeur_parametre\(\s*f?[\"']([a-z_.]+)(\{)?")


def _sources():
    for chemin in RACINE.rglob("*.py"):
        if "tests" in chemin.parts or "migrations" in chemin.parts:
            continue
        yield chemin, chemin.read_text(encoding="utf-8")


def test_toute_cle_lue_est_inventoriee():
    lues = set()
    for _, texte in _sources():
        for cle, dynamique in LECTURE.findall(texte):
            lues.add(cle + ("<régime>" if dynamique else ""))
    assert lues, "aucune lecture de paramètre trouvée : expression à revoir"
    assert lues <= set(INVENTAIRE), sorted(lues - set(INVENTAIRE))
    assert set(DEFAUTS) <= set(INVENTAIRE)


def test_aucune_valeur_n_est_presentee_comme_validee():
    """Seules exceptions : les valeurs que le porteur a fixées lui-même, nommées ici une par une."""
    decidees = {"verifications.delai_reception_heures": PORTEUR}
    assert {cle: v.source for cle, v in INVENTAIRE.items() if v.source != NON_VALIDEE} == decidees
    assert all(v.validation for v in INVENTAIRE.values())


def test_cle_inconnue_refusee():
    with pytest.raises(KeyError):
        defaut("planning.inexistant")


def test_commande_liste_l_inventaire():
    from kazern.organisation.management.commands.valeurs_par_defaut import tableau_markdown

    tableau = tableau_markdown()
    assert all(f"`{cle}`" in tableau for cle in INVENTAIRE)
