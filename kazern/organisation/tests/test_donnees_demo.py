"""La démo se charge de bout en bout sur une base vide, centrée sur Matoury."""

from io import StringIO

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_donnees_demo():
    from kazern.verifications.models import Fiche, Gabarit

    call_command("donnees_demo", stdout=StringIO())
    parties = dict(Gabarit.objects.values_list("nom", "fonction"))
    publies = {
        "VSAV — partie conducteur": "conducteur",
        "VSAV — cellule sanitaire": "equipier",
        "FPT — partie conducteur": "conducteur",
        "FPT — matériel et ARI": "equipier",
        "CCF — matériel feux de forêts": "equipier",
    }
    # Fiches générées en brouillon depuis l'armement type réel (FPT SR → FPT, CCFM → CCF : sans partie conducteur).
    generees = {
        f"{p} — {t}": f
        for t in ("VSAV", "VSAV HR", "FPT", "VID")
        for p, f in (("Conducteur", "conducteur"), ("Matériel", "equipier"))
    }
    assert parties == publies | generees | {"Matériel — CCF": "equipier"}
    assert not Gabarit.objects.filter(nom__in=list(generees), versions__publiee_le__isnull=False).exists()
    assert Fiche.objects.filter(version__gabarit__fonction="equipier").exists()
    # Pilote sur Matoury seul : pas d'autre centre, pas de double affectation.
    from kazern.organisation.models import CIS
    from kazern.personnel.models import AffectationCIS

    assert list(CIS.objects.values_list("code", flat=True)) == ["MAT"]
    assert not AffectationCIS.objects.filter(principale=False).exists()
