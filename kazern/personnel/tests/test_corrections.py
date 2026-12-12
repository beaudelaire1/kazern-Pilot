"""T104 (RF-29, A35) : corriger, terminer ou annuler une absence, un titre, un engagement."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.competences.eligibilite import Exigence
from kazern.competences.selectors import evaluer_agent
from kazern.comptes.models import Role
from kazern.personnel import corrections, services
from kazern.personnel.models import Absence, Engagement, MotifAbsence, Titre, TypeTitre

pytestmark = pytest.mark.django_db


@pytest.fixture
def cas(fabrique, org):
    compte = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    agent = fabrique.agent(org["a"], utilisateur=compte)
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["a"])
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    services.saisir_aptitude(agent, referent, statut="apte", decide_le=date(2020, 1, 1))
    debut = timezone.now() + timedelta(days=2)
    absence = Absence.objects.create(
        agent=agent, motif=MotifAbsence.objects.first(), debut=debut, fin=debut + timedelta(days=3), saisie_par=rh
    )
    return {"agent": agent, "compte": compte, "rh": rh, "absence": absence, "debut": debut}


def _url(cas, nature, pk, action):
    return reverse("personnel:corriger", args=[cas["agent"].uid, nature, pk, action])


def test_absence_annulee_rend_l_agent_proposable_et_reste_dans_l_historique(client, cas):
    agent, debut = cas["agent"], cas["debut"]
    assert not evaluer_agent(agent, Exigence("Libre"), debut, debut + timedelta(hours=12)).eligible
    connecter(client, cas["rh"])
    url = _url(cas, "absence", cas["absence"].pk, "annuler")
    assert client.post(url, {"motif": ""}).status_code == 200  # motif obligatoire
    assert Absence.objects.filter(pk=cas["absence"].pk).exists()
    assert client.post(url, {"motif": "Saisie sur le mauvais agent"}).status_code == 302
    assert not Absence.objects.filter(pk=cas["absence"].pk).exists()
    assert evaluer_agent(agent, Exigence("Libre"), debut, debut + timedelta(hours=12)).eligible
    (ev,) = corrections.historique(agent)
    assert ev.action == EvenementAudit.Action.SUPPRESSION and ev.apres["motif"] == "Saisie sur le mauvais agent"
    assert ev.avant["libelle"] and ev.avant["debut"]
    page = client.get(reverse("personnel:fiche", args=[agent.uid])).content.decode()
    assert "Historique des corrections" in page and "Saisie sur le mauvais agent" in page


def test_absence_terminee_par_anticipation(client, cas):
    connecter(client, cas["rh"])
    nouvelle = timezone.localtime(cas["debut"] + timedelta(days=1)).replace(second=0, microsecond=0)
    url = _url(cas, "absence", cas["absence"].pk, "terminer")
    trop_tard = timezone.localtime(cas["absence"].fin + timedelta(days=1))
    assert client.post(url, {"fin": f"{trop_tard:%Y-%m-%dT%H:%M}", "motif": "Reprise"}).status_code == 200
    assert client.post(url, {"fin": f"{nouvelle:%Y-%m-%dT%H:%M}", "motif": "Reprise anticipée"}).status_code == 302
    cas["absence"].refresh_from_db()
    assert cas["absence"].fin == nouvelle
    debut_libre = cas["debut"] + timedelta(days=2)
    assert evaluer_agent(cas["agent"], Exigence("Libre"), debut_libre, debut_libre + timedelta(hours=12)).eligible


def test_titre_corrige_recalcule_l_eligibilite(client, cas, org):
    agent = cas["agent"]
    permis = TypeTitre.objects.filter(sdis=org["sdis"]).first() or TypeTitre.objects.create(
        sdis=org["sdis"], code="C", libelle="Permis C"
    )
    titre = Titre.objects.create(agent=agent, type=permis, obtenu_le=date(2010, 1, 1), valide_jusqu_au=date(2020, 1, 1))
    exigence = Exigence("Conducteur", titres=(permis.pk,), noms_titres=((permis.pk, permis.libelle),))
    jour = cas["debut"] + timedelta(days=10)
    assert not evaluer_agent(agent, exigence, jour, jour + timedelta(hours=12)).eligible
    connecter(client, cas["rh"])
    reponse = client.post(
        _url(cas, "titre", titre.pk, "corriger"),
        {
            "type": permis.pk,
            "obtenu_le": "2010-01-01",
            "valide_jusqu_au": "2035-01-01",
            "correction-motif": "Date mal saisie",
        },
    )
    assert reponse.status_code == 302
    titre.refresh_from_db()
    assert titre.valide_jusqu_au == date(2035, 1, 1)
    assert evaluer_agent(agent, exigence, jour, jour + timedelta(hours=12)).eligible
    (ev,) = corrections.historique(agent)
    assert ev.avant["valide_jusqu_au"] == "01/01/2020" and ev.apres["valide_jusqu_au"] == "01/01/2035"


def test_engagement_annule_recale_la_date_de_sortie(client, cas):
    agent = cas["agent"]
    Engagement.objects.create(agent=agent, debut=date(2022, 1, 1), fin=date(2027, 1, 1))
    erreur = Engagement.objects.create(agent=agent, debut=date(2027, 1, 1), fin=date(2032, 1, 1))
    agent.date_sortie = date(2032, 1, 1)
    agent.save(update_fields=["date_sortie"])
    connecter(client, cas["rh"])
    assert client.post(_url(cas, "engagement", erreur.pk, "annuler"), {"motif": "Doublon"}).status_code == 302
    agent.refresh_from_db()
    assert agent.date_sortie == date(2027, 1, 1)


def test_droits_de_l_agent(client, cas):
    """L'agent corrige l'absence qu'il a saisie, pas celle posée par les RH, ni ses titres."""
    connecter(client, cas["compte"])
    assert client.get(_url(cas, "absence", cas["absence"].pk, "annuler")).status_code == 403
    sienne = Absence.objects.create(
        agent=cas["agent"],
        motif=MotifAbsence.objects.first(),
        debut=cas["debut"] + timedelta(days=10),
        fin=cas["debut"] + timedelta(days=11),
        saisie_par=cas["compte"],
    )
    assert client.post(_url(cas, "absence", sienne.pk, "annuler"), {"motif": "Finalement présent"}).status_code == 302
    page = client.get(reverse("personnel:fiche", args=[cas["agent"].uid])).content.decode()
    assert _url(cas, "absence", cas["absence"].pk, "annuler") not in page


def test_hors_perimetre(client, cas, fabrique, org):
    autre_rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=org["b"])
    connecter(client, autre_rh)
    assert client.get(_url(cas, "absence", cas["absence"].pk, "corriger")).status_code == 403
