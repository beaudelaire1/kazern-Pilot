"""Prévisions d'effectifs (P9.1) : calcul prévisionnel, postes vacants, carte de chaleur, alertes, écran de remise."""

from datetime import date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.core import kiosque
from kazern.core.temps import fuseau
from kazern.materiel.models import Engin, StatutEngin
from kazern.notifications.models import Notification
from kazern.organisation.models import Parametre
from kazern.personnel.models import Absence, MotifAbsence
from kazern.planning import previsions
from kazern.planning.models import AffectationGarde, Confirmation, Creneau, Disponibilite, ObjectifPOJ, Planning
from kazern.planning.tasks import alerter_poj
from kazern.registre.models import EvenementMainCourante


@pytest.fixture
def garde(centre):
    """Demain, garde 24 h du centre : objectif 2 par engin ; les deux postes tenus par deux agents qualifiés."""
    demain = timezone.localdate() + timedelta(days=1)
    planning = Planning.objects.create(cis=centre["cis"], mois=demain.replace(day=1), etat=Planning.Etat.PUBLIE)
    debut = datetime.combine(demain, time(7, 30), tzinfo=fuseau())
    creneau = Creneau.objects.create(
        planning=planning, modele=centre["modele"], debut=debut, fin=debut + timedelta(hours=24), regime="garde_postee"
    )
    creneau.engins.add(centre["engin"])
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["engin"].type, effectif_min=2)
    affectations = [
        AffectationGarde.objects.create(
            creneau=creneau,
            engin=centre["engin"],
            poste=poste,
            agent=agent,
            debut=creneau.debut,
            fin=creneau.fin,
            regime="garde_postee",
        )
        for poste, agent in zip(centre["postes"], centre["agents"][:2], strict=True)
    ]
    return {**centre, "creneau": creneau, "demain": demain, "affectations": affectations, "planning": planning}


def _absence(agent, creneau, chef):
    motif = MotifAbsence.objects.get_or_create(sdis=agent.sdis, code="MAL", defaults={"libelle": "Maladie"})[0]
    Absence.objects.create(
        agent=agent, motif=motif, debut=creneau.debut - timedelta(hours=1), fin=creneau.fin, saisie_par=chef
    )


def test_poj_tenu(garde, django_assert_max_num_queries):
    with django_assert_max_num_queries(25):
        p = previsions.prevoir(garde["cis"], timezone.localdate(), 7)
    (prevu,) = [c for c in p.creneaux if c.creneau == garde["creneau"]]
    assert (prevu.attendu, prevu.affectes, prevu.manque, prevu.sous_poj) == (2, 2, 0, False)
    assert prevu.etat == ("ok", "POJ tenu")
    assert timezone.localdate() in p.jours_non_planifies and garde["demain"] not in p.jours_non_planifies


def test_absence_posee_depuis_fait_tomber_le_poj(garde):
    """Un agent affecté puis absent ne compte plus ; son poste devient vacant ; un disponible est proposé."""
    perdu = garde["agents"][0]
    _absence(perdu, garde["creneau"], garde["chef"])
    dispo = garde["agents"][3]
    Disponibilite.objects.create(
        agent=dispo,
        cis=garde["cis"],
        modele=garde["modele"],
        jour=garde["demain"],
        debut=garde["creneau"].debut,
        fin=garde["creneau"].fin,
    )
    p = previsions.prevoir(garde["cis"], timezone.localdate(), 7)
    prevu = p.sous_poj[0]
    assert (prevu.affectes, prevu.manque) == (1, 1)
    assert [a.agent for a in prevu.perdus] == [perdu.nom_complet] and "absence" in prevu.perdus[0].motif
    assert [(v.engin, v.poste) for v in prevu.postes_vacants] == [("TST 1", "Chef")]
    assert prevu.renforts == [dispo.nom_complet]
    assert prevu.etat == ("attente", "1 manquant")


def test_derogation_justifiee_reste_comptee(garde):
    """Une dérogation de planning (repos, plafond, équité) justifiée n'empêche pas de compter l'agent."""
    a = garde["affectations"][0]
    AffectationGarde.objects.filter(pk=a.pk).update(justification_derogation="Accord du chef de centre")
    assert not previsions.prevoir(garde["cis"], timezone.localdate(), 7).sous_poj


@pytest.mark.parametrize("cause", ["absence", "inaptitude", "competence"])
def test_derogation_ne_masque_pas_une_ineligibilite(garde, org, cause):
    """T31 (A07) : affecté avec dérogation, puis absent, inapte ou sans compétence valide → n'est plus compté."""
    from kazern.competences.models import CompetenceAgent
    from kazern.personnel.models import Aptitude

    a = garde["affectations"][0]
    AffectationGarde.objects.filter(pk=a.pk).update(justification_derogation="Repos réduit, accord du chef")
    if cause == "absence":
        _absence(a.agent, garde["creneau"], garde["chef"])
    elif cause == "inaptitude":
        Aptitude.objects.create(
            agent=a.agent, statut="inapte_temporaire", decide_le=timezone.localdate(), saisi_par=garde["chef"]
        )
    else:
        CompetenceAgent.objects.filter(agent=a.agent).delete()
    prevu = previsions.prevoir(garde["cis"], timezone.localdate(), 7).sous_poj[0]
    assert (prevu.affectes, prevu.manque) == (1, 1)
    assert [p.agent for p in prevu.perdus] == [a.agent.nom_complet]
    assert prevu.perdus[0].motif


def test_competence_qui_expire_avant_la_garde(garde, org):
    """Une compétence dont la validité finit avant la garde rend l'affectation caduque (expiration à venir)."""
    from dateutil.relativedelta import relativedelta

    from kazern.competences.models import CompetenceAgent

    competence = org["competences"]["EQ_SAP"]
    competence.duree_validite_mois = 12
    competence.save()
    recente = timezone.localdate() - timedelta(days=30)
    CompetenceAgent.objects.filter(competence=competence).update(obtenue_le=recente, derniere_validation=recente)
    expiree = garde["demain"] - timedelta(days=1) - relativedelta(months=12)
    CompetenceAgent.objects.filter(agent=garde["agents"][1], competence=competence).update(
        obtenue_le=expiree, derniere_validation=expiree
    )
    prevu = previsions.prevoir(garde["cis"], timezone.localdate(), 7).sous_poj[0]
    assert prevu.perdus and prevu.perdus[0].agent == garde["agents"][1].nom_complet


def test_carte_de_chaleur(garde):
    _absence(garde["agents"][0], garde["creneau"], garde["chef"])
    _absence(garde["agents"][1], garde["creneau"], garde["chef"])
    carte = previsions.prevoir(garde["cis"], timezone.localdate(), 7).carte()
    assert len(carte.tranches) == 12 and len(carte.lignes) == 7
    jour = garde["demain"].weekday()
    case = carte.lignes[jour][1][4]  # 08 h - 10 h
    assert (case.valeur, case.niveau, case.libelle) == (2, "attente", "Jusqu'à 2 manquants")
    lendemain = carte.lignes[(jour + 1) % 7][1][3]  # 06 h - 08 h, la garde finit à 07 h 30
    assert lendemain.valeur == 2
    vide = carte.lignes[(jour + 3) % 7][1][0]
    assert (vide.niveau, vide.libelle) == ("vide", "Aucune garde")


def test_horizon_parametre_et_borne(garde):
    assert previsions.horizon(garde["cis"]) == (30, 7)
    Parametre.objects.create(
        sdis=garde["cis"].sdis, cis=garde["cis"], cle="poj.horizon_jours", valeur=500, date_effet=date(2020, 1, 1)
    )
    Parametre.objects.create(
        sdis=garde["cis"].sdis, cis=garde["cis"], cle="poj.anticipation_jours", valeur=3, date_effet=date(2020, 1, 1)
    )
    assert previsions.horizon(garde["cis"]) == (60, 3)


def test_alerte_au_chef_une_fois_par_manque(garde):
    _absence(garde["agents"][0], garde["creneau"], garde["chef"])
    assert alerter_poj() == 1
    notification = Notification.objects.get(destinataire=garde["chef"])
    assert notification.categorie == "poj" and "TST : 1 manquant" in notification.message
    assert alerter_poj() == 0  # même manque : pas de nouvelle alerte
    _absence(garde["agents"][1], garde["creneau"], garde["chef"])
    assert alerter_poj() == 1  # le manque s'aggrave : nouvelle alerte


def test_alerte_hors_delai_d_anticipation(garde):
    Parametre.objects.create(
        sdis=garde["cis"].sdis, cis=garde["cis"], cle="poj.anticipation_jours", valeur=1, date_effet=date(2020, 1, 1)
    )
    _absence(garde["agents"][0], garde["creneau"], garde["chef"])
    assert alerter_poj() == 0  # la garde de demain est au-delà d'un jour d'anticipation (aujourd'hui seul)


def test_ecran_previsions(client, garde, fabrique):
    _absence(garde["agents"][0], garde["creneau"], garde["chef"])
    connecter(client, garde["chef"])
    page = client.get(reverse("planning:previsions")).content.decode()
    assert "Carte de chaleur" in page and "Créneaux à compléter" in page and "Poste vacant" in page
    assert "ne tiendra pas" in page and "Compléter la garde" in page
    agent = fabrique.utilisateur(Role.AGENT, cis=garde["cis"])
    connecter(client, agent)
    assert client.get(reverse("planning:previsions")).status_code == 403


# --- Écran de remise (kiosque) --------------------------------------------------------------------


def test_kiosque(client, garde, fabrique):
    maintenant = timezone.now()
    en_cours = Creneau.objects.create(
        planning=garde["planning"],
        modele=garde["modele"],
        debut=maintenant - timedelta(hours=2),
        fin=maintenant + timedelta(hours=2),
        regime="garde_postee",
    )
    en_cours.engins.add(garde["engin"])
    AffectationGarde.objects.create(
        creneau=en_cours,
        engin=garde["engin"],
        poste=garde["postes"][0],
        agent=garde["agents"][4],
        debut=en_cours.debut,
        fin=en_cours.fin,
        regime="garde_postee",
    )
    Engin.objects.create(
        cis=garde["cis"],
        type=garde["engin"].type,
        indicatif="TST 2",
        statut=StatutEngin.MAINTENANCE,
        motif_indisponibilite="Freins",
    )
    EvenementMainCourante.objects.create(
        cis=garde["cis"], horodatage=maintenant, categorie="consigne", texte="Portail en panne", auteur=garde["chef"]
    )
    Confirmation.objects.create(
        affectation=garde["affectations"][0],
        creneau=garde["creneau"],
        agent=garde["agents"][0],
        debut=garde["creneau"].debut,
        etat=Confirmation.Etat.ATTENTE,
    )
    ecran = kiosque.ecran(garde["cis"])
    assert len(ecran.gardes) == 1 and [e.engin.indicatif for e in ecran.gardes[0].engins] == ["TST 1"]
    assert [e.indicatif for e in ecran.indisponibles] == ["TST 2"]
    assert ecran.prochaines[0].etat == ("attente", "1 en attente")
    agent = fabrique.utilisateur(Role.AGENT, cis=garde["cis"])
    fabrique.agent(garde["cis"], utilisateur=agent)
    connecter(client, agent)
    reponse = client.get(reverse("core:kiosque"))
    page = reponse.content.decode()
    assert reponse.status_code == 200 and reponse["Cache-Control"] == "no-store"
    assert 'http-equiv="refresh" content="60"' in page and "Portail en panne" in page and "Freins" in page
    assert garde["agents"][4].nom.upper() in page and "à pourvoir" in page  # second poste vacant


def test_kiosque_masque_les_brouillons(client, garde):
    Planning.objects.filter(pk=garde["planning"].pk).update(etat=Planning.Etat.BROUILLON)
    assert not kiosque.ecran(garde["cis"]).prochaines


def test_kiosque_hors_perimetre(client, garde, fabrique, org):
    ailleurs = fabrique.utilisateur(Role.AGENT, cis=org["b"])
    connecter(client, ailleurs)
    page = client.get(reverse("core:kiosque")).content.decode()
    assert garde["cis"].nom not in page


def _confirmer(garde, rang, etat, affectation=True):
    Confirmation.objects.create(
        affectation=garde["affectations"][rang] if affectation else None,
        creneau=garde["creneau"],
        agent=garde["agents"][rang],
        debut=garde["creneau"].debut,
        etat=etat,
    )


def test_kiosque_confirmations_rapportees_aux_affectations(garde):
    """T49 (A19) : zéro demande n'est jamais « Tous confirmés » ; partiel, attente, refus et complet."""
    E = Confirmation.Etat

    def ligne():
        (p,) = kiosque.ecran(garde["cis"]).prochaines
        return p.etat, p.detail

    assert ligne() == (("a_faire", "2 demandes non émises"), "0/2 confirmé")
    _confirmer(garde, 0, E.CONFIRMEE)
    assert ligne() == (("a_faire", "1 demande non émise"), "1/2 confirmé")
    _confirmer(garde, 1, E.ATTENTE)
    assert ligne()[0] == ("attente", "1 en attente")
    Confirmation.objects.filter(agent=garde["agents"][1]).update(etat=E.CONFIRMEE)
    assert ligne() == (("ok", "Tous confirmés"), "2/2 confirmés")
    # Refus : l'affectation est supprimée, la trace demeure.
    garde["affectations"][1].delete()
    Confirmation.objects.filter(agent=garde["agents"][1]).update(etat=E.REFUSEE)
    assert ligne()[0] == ("alerte", "1 refus")


def test_kiosque_garde_sans_affectation_et_planning_non_publie(garde):
    AffectationGarde.objects.filter(creneau=garde["creneau"]).delete()
    (p,) = kiosque.ecran(garde["cis"]).prochaines
    assert p.etat == ("inactif", "Aucun agent affecté")
    Planning.objects.filter(pk=garde["planning"].pk).update(etat=Planning.Etat.BROUILLON)
    assert kiosque.ecran(garde["cis"]).prochaines == []
