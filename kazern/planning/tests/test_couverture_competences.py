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
    assert bloquants == ["N'a pas l'UV « Équipier incendie »"]


def test_liste_des_candidats_motifs_en_clair(client, centre):
    """Demande du 12/12 : chaque agent non affectable porte un motif clair, aucun groupe n'est replié."""
    from django.urls import reverse

    from conftest import connecter
    from kazern.personnel.models import Aptitude

    agent = centre["agents"][0]
    Aptitude.objects.filter(agent=agent).update(valide_jusqu_au=date(2025, 6, 30))
    creneau = _planning(centre).creneaux.first()
    connecter(client, centre["chef"])
    page = client.get(
        reverse("planning:candidats", args=[creneau.pk]) + f"?engin={centre['engin'].pk}&poste={centre['postes'][0].pk}"
    )
    contenu = page.content.decode()
    assert page.status_code == 200
    assert "Inapte : aptitude échue le 30/06/2025 (visite à renouveler)" in contenu
    assert "Non affectables" in contenu and "<details" in contenu and "open" in contenu
    assert "data-filtre-candidats" in contenu
