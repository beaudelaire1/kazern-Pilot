"""RF-31 (demande du porteur, 12/12/2026) : un chef d'équipe est proposé comme équipier."""

from datetime import date

import pytest

from kazern.competences.models import CompetenceAgent
from kazern.materiel.models import Engin, PosteArmement, TypeEngin
from kazern.planning import services
from kazern.planning.models import Creneau

from .conftest import _planning

pytestmark = pytest.mark.django_db


def test_chef_d_equipe_seul_proposable_equipier_incendie(centre, org, fabrique):
    fpt = TypeEngin.objects.create(sdis=org["sdis"], code="FPTT", libelle="Fourgon de test")
    equipier = PosteArmement.objects.create(type_engin=fpt, libelle="Équipier", fonction="equipier", ordre=1)
    equipier.competences.set([org["competences"]["EQ_INC"]])
    engin = Engin.objects.create(cis=centre["cis"], type=fpt, indicatif="FPT 1")
    agent = centre["agents"][0]
    CompetenceAgent.objects.create(
        agent=agent,
        competence=org["competences"]["CE_INC"],
        obtenue_le=date(2020, 1, 1),
        derniere_validation=date(2020, 1, 1),
    )
    planning = _planning(centre)
    creneau = Creneau.objects.filter(planning=planning).order_by("debut")[3]
    creneau.engins.add(engin)
    verdict, bloquants, _ = services.verifier_affectation(creneau, engin, equipier, agent)
    assert verdict.eligible and not bloquants
    # Un agent qui n'a que l'équipier SAP reste bloqué sur un poste incendie.
    _, bloquants, _ = services.verifier_affectation(creneau, engin, equipier, centre["agents"][1])
    assert bloquants == ["Équipier incendie non détenue"]
