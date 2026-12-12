"""Qui peut faire une vérification : les agents de garde, chacun selon sa formation et son aptitude.

Exemple du terrain : un sapeur équipier VSAV de garde vérifie le VSAV (la cellule), pas le
CCF ni la partie conducteur du VSAV s'il n'a pas le permis et la compétence de conduite.
"""

import json
import uuid
from datetime import date, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.competences.models import CompetenceAgent
from kazern.comptes.models import Role
from kazern.core.temps import instant_local
from kazern.materiel.models import Engin, PosteArmement, TypeEngin
from kazern.personnel.models import Aptitude
from kazern.planning.models import AffectationGarde, Creneau, ModeleCreneau, Planning
from kazern.verifications import services
from kazern.verifications.models import Fiche

pytestmark = pytest.mark.django_db

SIGNATURE = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def _type(org, code, postes):
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code=code, libelle=code)
    for ordre, (fonction, competence) in enumerate(postes):
        poste = PosteArmement.objects.create(type_engin=type_engin, libelle=fonction, fonction=fonction, ordre=ordre)
        poste.competences.set([org["competences"][competence]])
    return type_engin


def _qualifier(agent, org, *codes):
    for code in codes:
        CompetenceAgent.objects.create(
            agent=agent,
            competence=org["competences"][code],
            obtenue_le=date(2020, 1, 1),
            derniere_validation=timezone.localdate() - timedelta(days=30),
        )


def _gabarit(org, chef, type_engin, nom, fonction):
    structure = {"sections": [{"id": "s", "titre": "S", "elements": [{"id": "e", "libelle": "Point", "type": "etat"}]}]}
    g = services.creer_gabarit(org["sdis"], nom, type_engin=type_engin, structure=structure, fonction=fonction)
    services.publier(g.brouillon(), chef)
    return g


@pytest.fixture
def centre(org, fabrique):
    """Un VSAV et un CCF à Centre A, une garde en cours ; un équipier VSAV de garde, qualifié EQ_SAP."""
    cis = org["a"]
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    vsav_type = _type(org, "VSX", [("conducteur", "COD_VSAV"), ("equipier", "EQ_SAP")])
    ccf_type = _type(org, "CCX", [("conducteur", "COD_CCF"), ("equipier", "EQ_INC")])
    vsav = Engin.objects.create(cis=cis, type=vsav_type, indicatif="VSAV 1")
    ccf = Engin.objects.create(cis=cis, type=ccf_type, indicatif="CCF 1")
    maintenant = timezone.localtime()
    jour = maintenant.date() if maintenant.time() >= time(7, 30) else maintenant.date() - timedelta(days=1)
    modele = ModeleCreneau.objects.create(cis=cis, libelle="24 h", code="24H", heure_debut=time(7, 30), duree_heures=24)
    planning = Planning.objects.create(cis=cis, mois=jour.replace(day=1), etat=Planning.Etat.PUBLIE)
    debut = instant_local(jour, time(7, 30))
    creneau = Creneau.objects.create(
        planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=24), regime=modele.regime
    )
    creneau.engins.add(vsav, ccf)

    def agent(qualifs, de_garde=True, statut_aptitude="apte"):
        compte = fabrique.utilisateur(Role.AGENT, cis=cis)
        a = fabrique.agent(cis, utilisateur=compte)
        Aptitude.objects.create(agent=a, statut=statut_aptitude, decide_le=date(2024, 1, 1), saisi_par=chef)
        _qualifier(a, org, *qualifs)
        if de_garde:
            AffectationGarde.objects.create(
                creneau=creneau,
                engin=vsav,
                poste=vsav_type.postes.get(fonction="equipier"),
                agent=a,
                debut=creneau.debut,
                fin=creneau.fin,
                regime=modele.regime,
            )
        return compte, a

    return {
        "cis": cis,
        "vsav": vsav,
        "ccf": ccf,
        "chef": chef,
        "agent": agent,
        "vsav_cellule": _gabarit(org, chef, vsav_type, "VSAV — cellule", "equipier"),
        "vsav_conducteur": _gabarit(org, chef, vsav_type, "VSAV — conducteur", "conducteur"),
        "ccf_materiel": _gabarit(org, chef, ccf_type, "CCF — matériel", "equipier"),
    }


def _droit(a, engin, fonction):
    return services.droit_de_saisie(a, cis_id=engin.cis_id, engin=engin, fonction=fonction)


def test_equipier_vsav_verifie_le_vsav_pas_le_ccf(centre):
    _, equipier = centre["agent"](["EQ_SAP"])
    assert _droit(equipier, centre["vsav"], "equipier")
    refus = _droit(equipier, centre["ccf"], "equipier")
    assert not refus and "CCX" in refus.motif
    assert not _droit(equipier, centre["vsav"], "conducteur")


def test_conducteur_qualifie_fait_la_partie_conducteur(centre):
    _, conducteur = centre["agent"](["EQ_SAP", "COD_VSAV"])
    from kazern.personnel.models import Titre, TypeTitre

    Titre.objects.create(agent=conducteur, type=TypeTitre.objects.get(code="B"), obtenu_le=date(2010, 1, 1))
    assert _droit(conducteur, centre["vsav"], "conducteur")


def test_hors_garde_personne_ne_verifie(centre):
    _, absent = centre["agent"](["EQ_SAP", "EQ_INC"], de_garde=False)
    refus = _droit(absent, centre["vsav"], "equipier")
    assert not refus and "pas de garde" in refus.motif


def test_aptitude_restreinte_bloque(centre):
    _, inapte = centre["agent"](["EQ_SAP"], statut_aptitude="inapte_temp")
    assert not _droit(inapte, centre["vsav"], "equipier")


def test_lecture_seule_avec_motif_et_saisie_de_bout_en_bout(client, centre):
    compte, equipier = centre["agent"](["EQ_SAP"])
    cellule = services.fiche_ponctuelle(centre["vsav"], gabarit=centre["vsav_cellule"])
    ccf = services.fiche_ponctuelle(centre["ccf"], gabarit=centre["ccf_materiel"])
    connecter(client, compte)

    # La liste propose la cellule du VSAV en saisie et le CCF en lecture seule, motif à l'appui.
    reponse = client.get(reverse("verifications:a_faire") + f"?cis={centre['cis'].pk}")
    fiches = {f.pk: f for f in reponse.context["autres"] + reponse.context["mes_fiches"]}
    assert fiches[cellule.pk].saisissable and not fiches[ccf.pk].saisissable
    assert "Lecture seule" in reponse.content.decode()

    # Fiche du CCF : lecture seule, motif affiché, pas de formulaire.
    page = client.get(reverse("verifications:saisie", args=[ccf.uid]), follow=True).content.decode()
    assert "Fiche en lecture seule" in page and "CCX" in page and "data-saisie" not in page

    # Cellule du VSAV : le formulaire s'ouvre avec ses champs, la saisie est enregistrée et signée.
    page = client.get(reverse("verifications:saisie", args=[cellule.uid])).content.decode()
    assert 'name="e-etat"' in page and "data-signer" in page
    donnees = {
        "saisie": str(uuid.uuid4()),
        "fiche": str(cellule.uid),
        "version": cellule.version_id,
        "reponses": {"e": {"etat": "ok"}},
        "signature": SIGNATURE,
        "debut": (timezone.now() - timedelta(minutes=5)).isoformat(),
        "fin": timezone.now().isoformat(),
    }
    reponse = client.post(reverse("verifications:synchro"), json.dumps(donnees), content_type="application/json")
    assert reponse.status_code == 200 and reponse.json()["etat"] == "enregistree"
    cellule.refresh_from_db()
    assert cellule.statut == Fiche.Statut.SIGNEE and cellule.reponses["e"]["etat"] == "ok"

    # La synchronisation refuse aussi la partie pour laquelle l'agent n'est pas qualifié.
    donnees |= {"saisie": str(uuid.uuid4()), "fiche": str(ccf.uid), "version": ccf.version_id}
    reponse = client.post(reverse("verifications:synchro"), json.dumps(donnees), content_type="application/json")
    assert reponse.status_code == 422


def test_faire_une_verification_ne_propose_que_les_engins_de_sa_qualification(client, centre):
    compte, _ = centre["agent"](["EQ_SAP"])
    connecter(client, compte)
    page = client.get(reverse("verifications:choisir_engin")).content.decode()
    assert reverse("verifications:engin", args=[centre["vsav"].pk]) in page
    assert reverse("verifications:engin", args=[centre["ccf"].pk]) not in page
    assert "1 autre engin" in page


def test_faire_une_verification_hors_garde(client, centre):
    compte, _ = centre["agent"](["EQ_SAP"], de_garde=False)
    connecter(client, compte)
    page = client.get(reverse("verifications:choisir_engin")).content.decode()
    assert "pas de garde" in page
    assert reverse("verifications:engin", args=[centre["vsav"].pk]) not in page


def test_parc_propose_faire_une_verification_aux_agents(client, centre):
    compte, _ = centre["agent"](["EQ_SAP"])
    connecter(client, compte)
    page = client.get(reverse("materiel:parc")).content.decode()
    assert reverse("verifications:choisir_engin") in page



def test_saisie_ponctuelle_conducteur_non_qualifie_refuse(client, centre):
    compte, _ = centre["agent"](["EQ_SAP"])
    connecter(client, compte)
    donnees = {
        "saisie": str(uuid.uuid4()),
        "fiche": str(uuid.uuid4()),
        "version": centre["vsav_conducteur"].version_publiee().pk,
        "engin": centre["vsav"].pk,
        "reponses": {"e": {"etat": "ok"}},
        "signature": SIGNATURE,
    }
    reponse = client.post(reverse("verifications:synchro"), json.dumps(donnees), content_type="application/json")
    assert reponse.status_code == 422
    assert set(reponse.json()) == {"erreur"}
    assert not Fiche.objects.exists()


def test_poste_absent_ne_confere_pas_de_qualification(centre):
    _, equipier = centre["agent"](["EQ_SAP"])
    type_engin = centre["vsav"].type
    type_engin.postes.filter(fonction="conducteur").delete()
    assert not _droit(equipier, centre["vsav"], "conducteur")
