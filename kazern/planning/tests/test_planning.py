"""Planning des gardes : contrôles, propriétés du 21.6, cycle de vie, échanges, vues (spec 4, 22.1)."""

from datetime import date, time, timedelta

import pytest
from dateutil.relativedelta import relativedelta
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import connecter
from kazern.competences.models import CompetenceAgent
from kazern.comptes.models import Role
from kazern.core.temps import duree_heures
from kazern.materiel.models import Engin, PosteArmement, TypeEngin
from kazern.notifications.models import Notification
from kazern.personnel.models import Aptitude
from kazern.planning import services
from kazern.planning.models import AffectationGarde, Disponibilite, Echange, JetonCalendrier, ModeleCreneau, Planning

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


# --- Paramétrage et créneaux -----------------------------------------------------------------


def test_creation_planning_un_creneau_par_jour(centre):
    planning = _planning(centre)
    nb_jours = ((MOIS + relativedelta(months=1)) - MOIS).days
    assert planning.creneaux.count() == nb_jours
    assert all(c.engins.count() == 1 for c in planning.creneaux.all())
    # Idempotent : recréer ne duplique rien.
    services.creer_planning(centre["cis"], MOIS)
    assert planning.creneaux.count() == nb_jours


def test_garde_24h_au_changement_d_heure(centre, settings):
    """Spec 21.6 / 22.2 : une garde de 24 h qui traverse le changement d'heure dure 23 h ou 25 h."""
    settings.TIME_ZONE = "Europe/Paris"
    from kazern.core.temps import periode_creneau

    debut, fin = periode_creneau(date(2026, 10, 24), time(7, 30), timedelta(hours=24))
    assert duree_heures(debut, fin) == 25
    debut, fin = periode_creneau(date(2026, 3, 28), time(7, 30), timedelta(hours=24))
    assert duree_heures(debut, fin) == 23


# --- Contrôles (spec 4.4) ------------------------------------------------------------------


def test_double_affectation_interdite_par_la_base(centre):
    planning = _planning(centre)
    creneau = planning.creneaux.first()
    agent = centre["agents"][0]
    AffectationGarde.objects.create(
        creneau=creneau,
        engin=centre["engin"],
        poste=centre["postes"][0],
        agent=agent,
        debut=creneau.debut,
        fin=creneau.fin,
        regime=creneau.regime,
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AffectationGarde.objects.create(
            creneau=creneau,
            engin=centre["engin"],
            poste=centre["postes"][1],
            agent=agent,
            debut=creneau.debut + timedelta(hours=2),
            fin=creneau.fin + timedelta(hours=2),
            regime=creneau.regime,
        )


def test_affectation_bloquee_si_ineligible_ou_inapte(centre, org, fabrique):
    planning = _planning(centre)
    creneau = planning.creneaux.first()
    sans_competence = fabrique.agent(centre["cis"])
    Aptitude.objects.create(agent=sans_competence, statut="apte", decide_le=date(2024, 1, 1), saisi_par=centre["chef"])
    with pytest.raises(services.ErreurBloquante):
        services.affecter(creneau, centre["engin"], centre["postes"][0], sans_competence, centre["chef"])
    inapte = centre["agents"][0]
    Aptitude.objects.create(agent=inapte, statut="inapte_temp", decide_le=date(2025, 1, 1), saisi_par=centre["chef"])
    with pytest.raises(services.ErreurBloquante) as erreur:
        services.affecter(creneau, centre["engin"], centre["postes"][0], inapte, centre["chef"])
    assert "inapte" in str(erreur.value)
    assert not AffectationGarde.objects.exists()


def test_repos_insuffisant_exige_une_justification(centre):
    planning = _planning(centre)
    premier, second = list(planning.creneaux.order_by("debut")[:2])
    agent = centre["agents"][0]
    services.affecter(premier, centre["engin"], centre["postes"][0], agent, centre["chef"])
    with pytest.raises(services.JustificationRequise) as erreur:
        services.affecter(second, centre["engin"], centre["postes"][0], agent, centre["chef"])
    assert "repos insuffisant" in str(erreur.value)
    affectation = services.affecter(
        second, centre["engin"], centre["postes"][0], agent, centre["chef"], "Renfort exceptionnel"
    )
    assert affectation.justification_derogation == "Renfort exceptionnel"


def test_poste_deja_tenu(centre):
    creneau = _planning(centre).creneaux.first()
    services.affecter(creneau, centre["engin"], centre["postes"][0], centre["agents"][0], centre["chef"])
    with pytest.raises(services.ErreurBloquante):
        services.affecter(creneau, centre["engin"], centre["postes"][0], centre["agents"][1], centre["chef"])


# --- Génération (spec 4.3, 21.5, 21.6) ---------------------------------------------------------


def test_generation_deterministe_et_sans_ecriture(centre):
    _dispos(centre)
    planning = _planning(centre)
    a = services.generer_proposition(planning)
    b = services.generer_proposition(planning)
    assert a.affectations == b.affectations and a.non_pourvus == b.non_pourvus
    assert a.affectations
    assert not AffectationGarde.objects.exists()


def test_generation_respecte_eligibilite_repos_et_disponibilites(centre, fabrique):
    _dispos(centre, centre["agents"][:5])
    indisponible = centre["agents"][5]
    planning = _planning(centre)
    services.appliquer_proposition(planning, centre["chef"])
    affectations = list(AffectationGarde.objects.order_by("agent_id", "debut"))
    assert affectations
    assert indisponible.pk not in {a.agent_id for a in affectations}
    # Aucune affectation proposée ne viole un contrôle bloquant ni le repos.
    for precedente, suivante in zip(affectations, affectations[1:], strict=False):
        if precedente.agent_id == suivante.agent_id:
            assert suivante.debut - precedente.fin >= timedelta(hours=11)
    # Équité : la charge est répartie (écart d'au plus quelques gardes).
    charges = [AffectationGarde.objects.filter(agent=a).count() for a in centre["agents"][:5]]
    assert max(charges) - min(charges) <= 3


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(decalages=st.lists(st.integers(min_value=-30, max_value=30), min_size=2, max_size=6))
def test_propriete_jamais_deux_affectations_qui_se_chevauchent(centre, decalages):
    """Spec 21.6 : quelle que soit la suite d'écritures, jamais de chevauchement pour un même agent."""
    planning = _planning(centre)
    creneaux = list(planning.creneaux.order_by("debut")[:3])
    agent = centre["agents"][0]
    with transaction.atomic():
        sid = transaction.savepoint()
        for i, decalage in enumerate(decalages):
            c = creneaux[i % len(creneaux)]
            try:
                with transaction.atomic():
                    AffectationGarde.objects.create(
                        creneau=c,
                        engin=centre["engin"],
                        poste=centre["postes"][i % 2],
                        agent=agent,
                        debut=c.debut + timedelta(hours=decalage),
                        fin=c.fin + timedelta(hours=decalage),
                        regime=c.regime,
                    )
            except IntegrityError:
                pass
        periodes = sorted(AffectationGarde.objects.filter(agent=agent).values_list("debut", "fin"))
        for (_d1, f1), (d2, _) in zip(periodes, periodes[1:], strict=False):
            assert f1 <= d2
        transaction.savepoint_rollback(sid)


# --- Cycle de vie (spec 4.5) ------------------------------------------------------------------


def test_publication_puis_modification_notifiees(centre):
    planning = _planning(centre)
    creneau = planning.creneaux.first()
    agent = centre["agents"][0]
    services.affecter(creneau, centre["engin"], centre["postes"][0], agent, centre["chef"])
    assert services.publier(planning, centre["chef"]) == 1
    assert Notification.objects.filter(destinataire=agent.utilisateur, titre__contains="publié").exists()
    autre = centre["agents"][1]
    services.affecter(creneau, centre["engin"], centre["postes"][1], autre, centre["chef"])
    assert Notification.objects.filter(destinataire=autre.utilisateur, titre="Nouvelle garde").exists()
    with pytest.raises(services.ErreurBloquante):
        services.publier(planning, centre["chef"])


def test_echange_demande_accord_validation(centre):
    planning = _planning(centre)
    creneau = planning.creneaux.first()
    titulaire, remplacant = centre["agents"][:2]
    affectation = services.affecter(creneau, centre["engin"], centre["postes"][0], titulaire, centre["chef"])
    echange = services.demander_echange(affectation, titulaire, remplacant, "Formation")
    with pytest.raises(services.ErreurBloquante):
        services.valider_echange(echange, centre["chef"], True)  # pas encore accepté
    services.repondre_echange(echange, remplacant, True)
    services.valider_echange(echange, centre["chef"], True)
    affectation.refresh_from_db()
    echange.refresh_from_db()
    assert affectation.agent == remplacant
    assert echange.etat == Echange.Etat.VALIDE


def test_echange_refuse_si_remplacant_ineligible(centre, fabrique):
    creneau = _planning(centre).creneaux.first()
    titulaire = centre["agents"][0]
    affectation = services.affecter(creneau, centre["engin"], centre["postes"][0], titulaire, centre["chef"])
    novice = fabrique.agent(centre["cis"])
    with pytest.raises(services.ErreurBloquante):
        services.demander_echange(affectation, titulaire, novice)


# --- Disponibilités (spec 4.2) ---------------------------------------------------------------


def test_disponibilites_date_limite_et_copie_de_semaine(centre):
    agent, cis, modele = centre["agents"][0], centre["cis"], centre["modele"]
    limite = services.date_limite_disponibilites(cis, MOIS)
    assert limite == (MOIS - relativedelta(months=1)).replace(day=15)
    with pytest.raises(services.ErreurBloquante):
        services.basculer_disponibilite(agent, cis, modele, MOIS, True, aujourd_hui=limite + timedelta(days=1))
    avant = limite - timedelta(days=3)
    lundi = MOIS + timedelta(days=(7 - MOIS.weekday()) % 7)
    services.basculer_disponibilite(agent, cis, modele, lundi, True, aujourd_hui=avant)
    services.basculer_disponibilite(agent, cis, modele, lundi + timedelta(days=2), True, aujourd_hui=avant)
    copies = services.copier_semaine(agent, cis, lundi, aujourd_hui=avant)
    jours = set(Disponibilite.objects.filter(agent=agent).values_list("jour", flat=True))
    assert copies == len(jours) - 2
    assert all(j.weekday() in (0, 2) for j in jours)
    assert lundi + timedelta(days=7) in jours


# --- Vues et étanchéité (spec 22.1) ----------------------------------------------------------


def test_pages_du_chef_de_centre(client, centre):
    _dispos(centre)
    planning = _planning(centre)
    connecter(client, centre["chef"])
    creneau = planning.creneaux.first()
    for url in [
        reverse("planning:calendrier") + f"?mois={MOIS:%Y-%m}",
        reverse("planning:generation", args=[planning.pk]),
        reverse("planning:creneau", args=[creneau.pk]),
        reverse("planning:candidats", args=[creneau.pk])
        + f"?engin={centre['engin'].pk}&poste={centre['postes'][0].pk}",
        reverse("planning:jour") + f"?jour={MOIS:%Y-%m-%d}",
        reverse("planning:compteurs"),
        reverse("planning:parametrage"),
        reverse("planning:echanges"),
    ]:
        assert client.get(url).status_code == 200, url
    reponse = client.post(reverse("planning:generation", args=[planning.pk]))
    assert reponse.status_code == 302 and AffectationGarde.objects.exists()
    pdf = client.get(reverse("planning:pdf", args=[planning.pk]))
    assert pdf["Content-Type"] == "application/pdf" and pdf.content.startswith(b"%PDF")


def test_affectation_manuelle_par_la_vue(client, centre):
    creneau = _planning(centre).creneaux.first()
    connecter(client, centre["chef"])
    client.post(
        reverse("planning:affecter", args=[creneau.pk]),
        {"engin": centre["engin"].pk, "poste": centre["postes"][0].pk, "agent": centre["agents"][0].pk},
    )
    assert AffectationGarde.objects.filter(agent=centre["agents"][0]).exists()


def test_agent_ne_voit_pas_le_brouillon_ni_ne_modifie(client, centre):
    planning = _planning(centre)
    agent = centre["agents"][0]
    connecter(client, agent.utilisateur)
    creneau = planning.creneaux.first()
    assert client.get(reverse("planning:creneau", args=[creneau.pk])).status_code == 404
    assert client.get(reverse("planning:generation", args=[planning.pk])).status_code == 403
    reponse = client.post(
        reverse("planning:affecter", args=[creneau.pk]),
        {"engin": centre["engin"].pk, "poste": centre["postes"][0].pk, "agent": agent.pk},
    )
    assert reponse.status_code in (403, 404)
    assert not AffectationGarde.objects.exists()
    for nom in ("mes_gardes", "disponibilites", "echanges", "jour", "calendrier"):
        assert client.get(reverse(f"planning:{nom}")).status_code == 200, nom


def test_chef_d_un_autre_centre_refuse(client, centre, org, fabrique):
    planning = _planning(centre)
    services.publier(planning, centre["chef"])
    chef_b = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["b"])
    connecter(client, chef_b)
    assert client.get(reverse("planning:creneau", args=[planning.creneaux.first().pk])).status_code == 403
    assert client.get(reverse("planning:pdf", args=[planning.pk])).status_code == 403
    assert client.post(reverse("planning:publier", args=[planning.pk])).status_code == 403


def test_basculer_disponibilite_htmx(client, centre):
    agent = centre["agents"][0]
    connecter(client, agent.utilisateur)
    jour = timezone.localdate() + relativedelta(months=1)
    reponse = client.post(
        reverse("planning:basculer_disponibilite"),
        {"modele": centre["modele"].pk, "jour": jour.isoformat(), "dispo": "1"},
        HTTP_HX_REQUEST="true",
    )
    assert reponse.status_code == 200
    ouverte = services.saisie_ouverte(centre["cis"], jour.replace(day=1))
    assert Disponibilite.objects.filter(agent=agent).exists() == ouverte
    assert b"dispo" in reponse.content


def test_flux_ics_secret_et_revocable(client, centre):
    planning = _planning(centre)
    agent = centre["agents"][0]
    services.affecter(planning.creneaux.first(), centre["engin"], centre["postes"][0], agent, centre["chef"])
    services.publier(planning, centre["chef"])
    jeton = JetonCalendrier.regenerer(agent)
    reponse = client.get(reverse("planning:ics", args=[jeton]))
    assert reponse.status_code == 200
    assert b"BEGIN:VEVENT" in reponse.content and b"Garde 24 h" in reponse.content
    assert client.get(reverse("planning:ics", args=["faux"])).status_code == 404
    JetonCalendrier.regenerer(agent)  # l'ancien lien ne marche plus
    assert client.get(reverse("planning:ics", args=[jeton])).status_code == 404


def test_verrouillage_des_plannings_passes(centre):
    planning = Planning.objects.create(cis=centre["cis"], mois=date(2020, 1, 1), etat=Planning.Etat.PUBLIE)
    assert services.verrouiller_plannings_termines() == 1
    planning.refresh_from_db()
    assert planning.etat == Planning.Etat.VERROUILLE
