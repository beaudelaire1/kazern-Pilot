"""La démo se charge de bout en bout sur une base vide, centrée sur Matoury."""

from io import StringIO

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_donnees_demo():
    from kazern.verifications.models import Fiche, Gabarit

    call_command("donnees_demo", stdout=StringIO())
    parties = dict(Gabarit.objects.values_list("nom", "fonction"))
    assert parties == {
        "VSAV — partie conducteur": "conducteur",
        "VSAV — cellule sanitaire": "equipier",
        "FPT — partie conducteur": "conducteur",
        "FPT — matériel et ARI": "equipier",
    }
    assert Fiche.objects.filter(version__gabarit__fonction="equipier").exists()
