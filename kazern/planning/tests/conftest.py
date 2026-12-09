"""Données de test communes du planning : un centre armé et six agents qualifiés."""

from datetime import date, time, timedelta

import pytest
from dateutil.relativedelta import relativedelta
from django.utils import timezone

from kazern.competences.models import CompetenceAgent
from kazern.comptes.models import Role
from kazern.materiel.models import Engin, PosteArmement, TypeEngin
from kazern.personnel.models import Aptitude
from kazern.planning import services
from kazern.planning.models import ModeleCreneau

MOIS = (timezone.localdate() + relativedelta(months=3)).replace(day=1)


@pytest.fixture
def centre(org, fabrique):
    """CIS A : un engin à deux postes (EQ_SAP), une garde 24 h, un chef de centre, six agents aptes et qualifiés."""
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="TST", libelle="Engin de test")
    postes = []
    for ordre, libelle in enumerate(["Chef", "Équipier"]):
        poste = PosteArmement.objects.create(type_engin=type_engin, libelle=libelle, fonction="equipier", ordre=ordre)
        poste.competences.set([org["competences"]["EQ_SAP"]])
        postes.append(poste)
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="TST 1")
    modele = ModeleCreneau.objects.create(
        cis=cis, libelle="Garde 24 h", code="24H", heure_debut=time(7, 30), duree_heures=24
    )
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    agents = []
    for _ in range(6):
        u = fabrique.utilisateur(Role.AGENT, cis=cis)
        agent = fabrique.agent(cis, utilisateur=u)
        Aptitude.objects.create(agent=agent, statut="apte", decide_le=date(2024, 1, 1), saisi_par=chef)
        CompetenceAgent.objects.create(
            agent=agent,
            competence=org["competences"]["EQ_SAP"],
            obtenue_le=date(2020, 1, 1),
            derniere_validation=date(2020, 1, 1),
        )
        agents.append(agent)
    return {"cis": cis, "engin": engin, "postes": postes, "modele": modele, "chef": chef, "agents": agents}


def _dispos(centre, agents=None):
    for agent in agents or centre["agents"]:
        jour = MOIS
        while jour.month == MOIS.month:
            services.basculer_disponibilite(
                agent, centre["cis"], centre["modele"], jour, True, aujourd_hui=MOIS - relativedelta(months=2)
            )
            jour += timedelta(days=1)


def _planning(centre):
    return services.creer_planning(centre["cis"], MOIS)
