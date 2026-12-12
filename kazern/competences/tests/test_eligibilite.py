"""Moteur d'éligibilité : règles, motifs lisibles, propriétés (spec 3.2, 21.6, 22.2)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from kazern.competences.eligibilite import (
    A_MAINTENIR,
    EXPIREE,
    SUSPENDUE,
    VALIDE,
    CompetenceDetenue,
    ContexteAgent,
    DecisionAptitude,
    Exigence,
    Indisponibilite,
    RegleCompetence,
    etat_competence,
    evaluer,
)

COD_VSAV = RegleCompetence(
    id=1, libelle="Conducteur VSAV", duree_validite_mois=36, fmpa_heures=None, fmpa_periode_mois=12, titres_requis=(10,)
)
EQ_SAP = RegleCompetence(
    id=2, libelle="Équipier SAP", duree_validite_mois=None, fmpa_heures=Decimal(12), fmpa_periode_mois=12
)
CA_SAP = RegleCompetence(
    id=3, libelle="Chef d'agrès SAP", duree_validite_mois=None, fmpa_heures=None, fmpa_periode_mois=12, prerequis=(2,)
)
REGLES = {r.id: r for r in (COD_VSAV, EQ_SAP, CA_SAP)}
CONDUCTEUR = Exigence("Conducteur VSAV", competences=(1,), fonction="conducteur")


def instant(jour: date, heure=8) -> datetime:
    return datetime(jour.year, jour.month, jour.day, heure, tzinfo=UTC) + timedelta(hours=3)  # 8 h à Cayenne


def agent(**options) -> ContexteAgent:
    ctx = ContexteAgent(agent_id=1, nom="Test")
    ctx.aptitudes = [DecisionAptitude("apte", date(2026, 1, 1), date(2027, 12, 31))]
    ctx.competences = {
        1: CompetenceDetenue(1, date(2020, 1, 1), options.pop("validation_vsav", date(2026, 1, 1))),
        2: CompetenceDetenue(2, date(2020, 1, 1), date(2020, 1, 1)),
    }
    ctx.titres = {10: None}
    ctx.libelles_titres = {10: "Permis B"}
    ctx.seances = [(date(2026, 6, 1), Decimal(14), frozenset({2}))]
    for cle, valeur in options.items():
        setattr(ctx, cle, valeur)
    return ctx


def test_agent_eligible():
    verdict = evaluer(agent(), CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 2)), REGLES)
    assert verdict.eligible and not verdict.motifs


def test_scenario_recette_competence_qui_expire_pendant_la_periode():
    """Spec 22.2 : « conducteur VSAV » expirant dans 10 jours, proposé dans 15 jours → refus motivé."""
    aujourd_hui = date(2026, 12, 9)
    ctx = agent(validation_vsav=aujourd_hui + timedelta(days=10) - timedelta(days=3 * 365 + 1))
    debut = instant(aujourd_hui + timedelta(days=15))
    verdict = evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=24), REGLES)
    assert not verdict.eligible
    assert any(m.startswith("UV « Conducteur VSAV » expirée le") for m in verdict.motifs)


def test_competence_qui_expire_pendant_le_creneau():
    ctx = agent(validation_vsav=date(2023, 9, 2))  # expire le 02/09/2026
    verdict = evaluer(ctx, CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 3)), REGLES)
    assert verdict.motifs == ("UV « Conducteur VSAV » expire le 02/09/2026, avant la fin de la garde",)


def test_inapte_et_restriction():
    ctx = agent(aptitudes=[DecisionAptitude("inapte_temp", date(2026, 1, 1), None)])
    assert evaluer(ctx, CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 2)), REGLES).motifs == (
        "Inapte temporaire (décision d'aptitude)",
    )
    ctx = agent(aptitudes=[DecisionAptitude("apte_restrictions", date(2026, 1, 1), None, ("conducteur",))])
    verdict = evaluer(ctx, CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 2)), REGLES)
    assert verdict.motifs == ("Inapte à la fonction « conducteur » (restriction d'aptitude)",)
    equipier = Exigence("Équipier", competences=(2,), fonction="équipier")
    assert evaluer(ctx, equipier, instant(date(2026, 9, 1)), instant(date(2026, 9, 2)), REGLES).eligible


def test_sans_aptitude_ni_permis():
    ctx = agent(aptitudes=[], titres={})
    motifs = evaluer(ctx, CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 2)), REGLES).motifs
    assert "Inapte : aucune décision d'aptitude enregistrée" in motifs and "N'a pas le titre « Permis B »" in motifs


def test_absence_qui_chevauche():
    debut = instant(date(2026, 9, 1))
    ctx = agent(
        indisponibilites=[
            Indisponibilite(debut + timedelta(hours=20), debut + timedelta(days=3), "absence (personnel)")
        ]
    )
    verdict = evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=24), REGLES)
    assert verdict.motifs == ("Indisponible : absence (personnel)",)
    # Une absence qui commence exactement à la fin du créneau ne chevauche pas.
    ctx = agent(indisponibilites=[Indisponibilite(debut + timedelta(hours=24), debut + timedelta(days=3), "absence")])
    assert evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=24), REGLES).eligible


def test_etats_et_prerequis():
    ctx = agent()
    jour = date(2026, 9, 1)
    assert etat_competence(ctx, EQ_SAP, REGLES, jour)[0] == VALIDE
    ctx.seances = []
    assert etat_competence(ctx, EQ_SAP, REGLES, jour)[0] == A_MAINTENIR
    ctx.competences[3] = CompetenceDetenue(3, date(2021, 1, 1), date(2021, 1, 1))
    ctx.competences[2].suspendue = True
    assert etat_competence(ctx, EQ_SAP, REGLES, jour)[0] == SUSPENDUE
    assert etat_competence(ctx, CA_SAP, REGLES, jour) == (SUSPENDUE, "prérequis « Équipier SAP » non valide")
    assert etat_competence(agent(validation_vsav=date(2020, 1, 1)), COD_VSAV, REGLES, jour)[0] == EXPIREE


@given(
    validation=st.dates(min_value=date(2018, 1, 1), max_value=date(2027, 1, 1)),
    jour=st.dates(min_value=date(2024, 1, 1), max_value=date(2028, 1, 1)),
    duree=st.integers(min_value=1, max_value=72),
)
def test_propriete_jamais_eligible_avec_une_competence_expiree(validation, jour, duree):
    """Spec 21.6 : aucune affectation inéligible — si le moteur dit oui, la compétence couvre tout le créneau."""
    ctx = agent(validation_vsav=validation)
    debut = instant(jour)
    verdict = evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=duree), REGLES)
    from dateutil.relativedelta import relativedelta

    expiration = validation + relativedelta(months=36)
    fin_locale = (debut + timedelta(hours=duree) - timedelta(hours=3)).date()
    if verdict.eligible:
        assert expiration >= fin_locale
    else:
        assert verdict.motifs


@given(st.permutations(list(range(5))))
def test_propriete_determinisme(ordre):
    """Mêmes données, même verdict, quel que soit l'ordre de chargement."""
    ctx = agent()
    ctx.indisponibilites = [
        Indisponibilite(instant(date(2026, 9, i + 1)), instant(date(2026, 9, i + 1), 12), f"abs {i}") for i in ordre
    ]
    verdict = evaluer(ctx, CONDUCTEUR, instant(date(2026, 9, 1)), instant(date(2026, 9, 6)), REGLES)
    assert verdict.motifs == tuple(f"Indisponible : abs {i}" for i in range(5))
    assert not verdict.eligible


# --- RF-31 : une compétence supérieure vaut ses prérequis (demande du porteur, 12/12/2026) -------

EQ_INC = RegleCompetence(
    id=4, libelle="Équipier incendie", duree_validite_mois=None, fmpa_heures=None, fmpa_periode_mois=12
)
CE_INC = RegleCompetence(
    id=5,
    libelle="Chef d'équipe incendie",
    duree_validite_mois=None,
    fmpa_heures=None,
    fmpa_periode_mois=12,
    prerequis=(4,),
)
CA_INC = RegleCompetence(
    id=6,
    libelle="Chef d'agrès incendie",
    duree_validite_mois=None,
    fmpa_heures=None,
    fmpa_periode_mois=12,
    prerequis=(5,),
)
HIERARCHIE = {r.id: r for r in (EQ_SAP, CA_SAP, EQ_INC, CE_INC, CA_INC)}
EQUIPIER_INC = Exigence("Équipier", competences=(4,), fonction="equipier")
CHEF_EQUIPE_INC = Exigence("Chef d'équipe", competences=(5,), fonction="chef_equipe")
EQUIPIER_SAP = Exigence("Équipier", competences=(2,), fonction="equipier")


def _seul(*detenues) -> ContexteAgent:
    ctx = agent()
    ctx.competences = {cid: CompetenceDetenue(cid, date(2020, 1, 1), date(2020, 1, 1)) for cid in detenues}
    return ctx


def test_chef_d_equipe_seul_tient_l_equipier_et_son_poste():
    debut = instant(date(2026, 9, 1))
    ctx = _seul(5)  # « passé chef d'équipe » sans que l'équipier ait été saisi
    assert evaluer(ctx, CHEF_EQUIPE_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible
    assert evaluer(ctx, EQUIPIER_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible
    assert etat_competence(ctx, EQ_INC, HIERARCHIE, date(2026, 9, 1)) == (VALIDE, "couverte par Chef d'équipe incendie")


def test_couverture_de_proche_en_proche():
    ctx = _seul(6)
    debut = instant(date(2026, 9, 1))
    assert evaluer(ctx, EQUIPIER_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible


def test_pas_de_couverture_hors_de_ses_prerequis():
    ctx = _seul(6)
    debut = instant(date(2026, 9, 1))
    verdict = evaluer(ctx, EQUIPIER_SAP, debut, debut + timedelta(hours=24), HIERARCHIE)
    assert verdict.motifs == ("N'a pas l'UV « Équipier SAP »",)


def test_inferieure_suspendue_reste_bloquante():
    ctx = _seul(4, 5)
    ctx.competences[4].suspendue = True
    debut = instant(date(2026, 9, 1))
    assert not evaluer(ctx, EQUIPIER_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible
    assert not evaluer(ctx, CHEF_EQUIPE_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible


def test_superieure_suspendue_ne_couvre_pas():
    ctx = _seul(5)
    ctx.competences[5].suspendue = True
    debut = instant(date(2026, 9, 1))
    assert not evaluer(ctx, EQUIPIER_INC, debut, debut + timedelta(hours=24), HIERARCHIE).eligible


# --- RF-32 : motif d'aptitude daté --------------------------------------------------------------


def test_aptitude_qui_arrive_a_echeance_avant_la_garde():
    ctx = agent(aptitudes=[DecisionAptitude("apte", date(2026, 1, 1), date(2026, 12, 31))])
    debut = instant(date(2027, 1, 5))
    assert evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=24), REGLES).motifs == (
        "Inapte : aptitude échue le 31/12/2026 (visite à renouveler)",
    )
    debut = instant(date(2026, 12, 31))
    assert evaluer(ctx, CONDUCTEUR, debut, debut + timedelta(hours=24), REGLES).motifs == (
        "Inapte en cours de garde : aptitude valable jusqu'au 31/12/2026 seulement",
    )
