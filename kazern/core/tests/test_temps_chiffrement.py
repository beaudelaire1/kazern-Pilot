from datetime import date, time, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kazern.core.chiffrement import chiffrer, dechiffrer
from kazern.core.temps import duree_heures, instant_local, periode_creneau

H24 = timedelta(hours=24)


@pytest.mark.parametrize(
    ("jour", "attendu"),
    [(date(2026, 3, 28), 23), (date(2026, 3, 29), 24), (date(2026, 10, 24), 25), (date(2026, 10, 25), 24)],
)
def test_garde_24h_traversant_un_changement_d_heure(jour, attendu):
    """Spec 22.2 : garde de 24 h traversant un changement d'heure → 23 h ou 25 h."""
    debut, fin = periode_creneau(jour, time(7, 30), H24, "Europe/Paris")
    assert duree_heures(debut, fin) == attendu


@given(st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 12, 31)))
def test_guyane_sans_changement_d_heure(jour):
    debut, fin = periode_creneau(jour, time(7, 0), H24, "America/Cayenne")
    assert duree_heures(debut, fin) == 24


@given(st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 12, 31)), st.sampled_from([12, 24]))
def test_duree_toujours_entre_moins_et_plus_une_heure(jour, heures):
    debut, fin = periode_creneau(jour, time(7, 30), timedelta(hours=heures), "Europe/Paris")
    assert heures - 1 <= duree_heures(debut, fin) <= heures + 1


def test_heure_inexistante_decalee():
    assert instant_local(date(2026, 3, 29), time(2, 30), "Europe/Paris").hour == 1


@given(st.text(max_size=200))
def test_chiffrement_aller_retour(texte):
    assert dechiffrer(chiffrer(texte)) == texte


def test_chiffrement_altere_refuse():
    valeur = chiffrer("apte")
    with pytest.raises(ValueError):
        dechiffrer(valeur[:-4] + "AAAA")
