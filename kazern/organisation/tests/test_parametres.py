from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from kazern.organisation.models import CIS, SDIS, Groupement, Parametre
from kazern.organisation.selectors import ParametreIntrouvable, valeur_parametre


def creer_cis(code="CIS1"):
    sdis, _ = SDIS.objects.get_or_create(code="973", defaults={"nom": "Guyane"})
    groupement, _ = Groupement.objects.get_or_create(sdis=sdis, nom="Centre")
    return CIS.objects.create(groupement=groupement, code=code, nom=f"Pilote {code}")


@pytest.mark.django_db
def test_valeur_en_vigueur_a_la_date():
    cis = creer_cis()
    Parametre.objects.create(cle="confirmation.delai_jours", sdis=cis.sdis, valeur=3, date_effet=date(2026, 1, 1))
    Parametre.objects.create(cle="confirmation.delai_jours", sdis=cis.sdis, valeur=5, date_effet=date(2026, 6, 1))
    assert valeur_parametre("confirmation.delai_jours", cis, date(2026, 3, 15)) == 3
    assert valeur_parametre("confirmation.delai_jours", cis, date(2026, 6, 1)) == 5


@pytest.mark.django_db
def test_le_cis_l_emporte_sur_le_sdis():
    cis, autre = creer_cis("A"), creer_cis("B")
    Parametre.objects.create(cle="poj.min", sdis=cis.sdis, valeur=6, date_effet=date(2026, 1, 1))
    Parametre.objects.create(cle="poj.min", sdis=cis.sdis, cis=cis, valeur=8, date_effet=date(2026, 1, 1))
    assert valeur_parametre("poj.min", cis, date(2026, 2, 1)) == 8
    assert valeur_parametre("poj.min", autre, date(2026, 2, 1)) == 6


@pytest.mark.django_db
def test_parametre_absent():
    cis = creer_cis()
    with pytest.raises(ParametreIntrouvable):
        valeur_parametre("inexistant", cis, date(2026, 1, 1))
    assert valeur_parametre("inexistant", cis, date(2026, 1, 1), defaut=None) is None


class ProprieteCalculsPasses(TestCase):
    """Spec 21.6 : tout calcul passé utilise les paramètres en vigueur à sa date."""

    # Chaque exemple écrit en base : sans délai imposé, la propriété ne dépend pas de la charge du poste.
    @settings(deadline=None)
    @given(
        st.lists(st.integers(min_value=0, max_value=3650), min_size=1, max_size=8, unique=True),
        st.integers(min_value=0, max_value=3700),
    )
    def test_ajouter_une_valeur_future_ne_change_pas_le_passe(self, decalages, jour_consulte):
        cis = creer_cis()
        origine = date(2020, 1, 1)
        for decalage in decalages:
            Parametre.objects.create(cle="x", sdis=cis.sdis, valeur=decalage, date_effet=origine + timedelta(decalage))
        consulte = origine + timedelta(jour_consulte)
        avant = valeur_parametre("x", cis, consulte, defaut=None)
        future = origine + timedelta(max(*decalages, jour_consulte) + 1)
        Parametre.objects.create(cle="x", sdis=cis.sdis, valeur=-1, date_effet=future)
        assert valeur_parametre("x", cis, consulte, defaut=None) == avant
        attendu = max((d for d in decalages if d <= jour_consulte), default=None)
        assert avant == attendu
