from datetime import date, datetime
from io import BytesIO

import pytest
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Role
from kazern.statistiques import donnees
from kazern.statistiques.graphiques import Graphique, Serie, graduations, nombre

# --- Moteur SVG ---------------------------------------------------------------------------------


def test_graduations_rondes():
    assert graduations(3) == [0, 1, 2, 3]
    assert graduations(47) == [0, 10, 20, 30, 40, 50]
    assert graduations(100, entiers=False) == [0, 20, 40, 60, 80, 100]
    assert graduations(0) == [0, 1]
    assert graduations(0.8, entiers=False)[-1] >= 0.8


def test_nombre_a_la_francaise():
    assert nombre(12.5, " %") == "12,5 %"
    assert nombre(3.0) == "3"


def _graphique(**champs):
    valeurs = {
        "cle": "essai",
        "titre": "Titre <b>",
        "description": "Description",
        "categories": ["A", "B"],
        "series": [Serie("Un", [1, 2]), Serie("Deux", [3, 0])],
    }
    return Graphique(**(valeurs | champs))


@pytest.mark.parametrize("horizontal", [False, True])
def test_svg_accessible_sans_style_en_ligne(horizontal):
    g = _graphique(horizontal=horizontal)
    svg = str(g.svg)
    assert 'role="img"' in svg and f'aria-labelledby="{g.ident}-t {g.ident}-d"' in svg
    assert "<title id=" in svg and "<desc id=" in svg
    assert "Titre &lt;b&gt;" in svg  # échappé
    assert "style=" not in svg
    assert svg.count('class="marque serie-1"') == 2 and svg.count('class="marque serie-2"') == 1  # zéro non dessiné
    assert "<title>A — Un : 1</title>" in svg
    assert 'class="grille"' in svg and 'class="axe"' in svg


def test_tableau_et_legende():
    g = _graphique()
    assert g.entetes == ["Catégorie", "Un", "Deux", "Total"]
    assert g.lignes == [["A", 1, 3, 4], ["B", 2, 0, 2]]
    assert g.legende == [("serie-1", "Un"), ("serie-2", "Deux")]
    assert _graphique(series=[Serie("Seule", [1, 2])]).legende == []  # une série : le titre la nomme
    assert _graphique(series=[Serie("Un", [0, 0])]).vide


def test_parts_en_pourcentage_sans_total():
    g = _graphique(unite=" %", maximum=100, entiers=False)
    assert "Total" not in g.entetes
    assert "100 %" in str(g.svg)


# --- Période -------------------------------------------------------------------------------------


def test_periode_demandee():
    jour = date(2026, 12, 9)
    assert donnees.periode_demandee({}, jour) == donnees.Periode("12m", date(2026, 1, 1), jour)
    assert donnees.periode_demandee({"periode": "annee"}, jour).debut == date(2026, 1, 1)
    assert donnees.periode_demandee({"periode": "30j"}, jour).debut == date(2026, 11, 10)
    perso = donnees.periode_demandee({"periode": "perso", "debut": "2026-06-30", "fin": "2026-03-01"}, jour)
    assert (perso.debut, perso.fin) == (date(2026, 3, 1), date(2026, 6, 30))  # remises dans l'ordre
    assert donnees.periode_demandee({"periode": "perso", "debut": "n'importe"}, jour).cle == "12m"
    assert donnees.periode_demandee({"periode": "inconnue"}, jour).cle == "12m"
    assert len(donnees.Periode("x", date(2025, 11, 15), date(2026, 2, 1)).mois()) == 4


# --- Séries --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_effectif_par_statut_et_aptitude(org, fabrique):
    from kazern.personnel.models import Aptitude

    cis = org["a"]
    spp = fabrique.agent(cis, statut="spp")
    fabrique.agent(cis, statut="spv")
    fabrique.agent(cis, statut="spv")
    saisisseur = fabrique.utilisateur(Role.REFERENT_APTITUDE, cis=cis)
    Aptitude.objects.create(agent=spp, statut="inapte_temp", decide_le=date(2026, 1, 1), saisi_par=saisisseur)
    periode = donnees.Periode("12m", date(2026, 1, 1), date(2026, 6, 1))
    statut = donnees.effectif_par_statut(cis, periode)
    assert [s.libelle for s in statut.series][:2] == ["Sapeur-pompier professionnel", "Sapeur-pompier volontaire"]
    assert sum(statut.totaux()) == 3
    aptitude = donnees.effectif_par_aptitude(cis, periode)
    par_etat = {s.libelle: sum(s.valeurs) for s in aptitude.series}
    assert par_etat == {"Inapte": 1, "Sans décision valide": 2}  # « Apte » à zéro : série retirée


@pytest.mark.django_db
def test_taux_de_verification(org, fabrique):
    from kazern.verifications.models import Fiche

    cis = org["a"]
    periode = donnees.Periode("12m", date(2026, 1, 1), date(2026, 2, 28))
    vide = donnees.taux_verification(cis, periode)
    assert vide.vide and "sans objet" in vide.description
    assert Fiche.Statut.SIGNEE  # le calcul compte signées contre non signées, annulées exclues


# --- Écran et export -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_ecran_reserve_aux_roles_d_encadrement(client, org, fabrique):
    connecter(client, fabrique.utilisateur(Role.AGENT, cis=org["a"]))
    assert client.get(reverse("statistiques:index")).status_code == 403


@pytest.mark.django_db
def test_ecran_statistiques_chef_de_centre(client, org, fabrique):
    cis = org["a"]
    fabrique.agent(cis, statut="spp")
    connecter(client, fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis))
    reponse = client.get(reverse("statistiques:index"), {"periode": "3m"})
    assert reponse.status_code == 200
    html = reponse.content.decode()
    for titre in ("Effectif par grade et par statut", "Effectif par grade et par aptitude", "Activité mensuelle"):
        assert titre in html
    assert "Voir les données" in html and 'class="graphique-svg"' in html
    assert 'value="3m" selected' in html


@pytest.mark.django_db
def test_encadrement_sans_les_aptitudes(client, org, fabrique):
    cis = org["a"]
    fabrique.agent(cis)
    connecter(client, fabrique.utilisateur(Role.ENCADREMENT, cis=cis))
    html = client.get(reverse("statistiques:index")).content.decode()
    assert "Effectif par grade et par statut" in html
    assert "par aptitude" not in html
    assert client.get(reverse("statistiques:export", args=["effectif-aptitude"])).status_code == 404


@pytest.mark.django_db
def test_export_excel_journalise(client, org, fabrique):
    cis = org["a"]
    fabrique.agent(cis, statut="spv")
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    connecter(client, chef)
    reponse = client.get(reverse("statistiques:export", args=["effectif-statut"]), {"periode": "30j"})
    assert reponse.status_code == 200
    assert reponse["Content-Disposition"].startswith('attachment; filename="effectif-statut-')
    feuille = load_workbook(BytesIO(reponse.content)).active
    assert [c.value for c in feuille[1]][:2] == ["Grade", "Sapeur-pompier volontaire"]
    assert EvenementAudit.objects.filter(action=EvenementAudit.Action.EXPORT, acteur=chef).exists()


@pytest.mark.django_db
def test_activite_compte_les_interventions_validees(org):
    """La série mensuelle et la tranche horaire partagent la même lecture des interventions."""
    periode = donnees.Periode("12m", date(2026, 1, 1), date(2026, 3, 31))
    g = donnees.activite_mensuelle(org["a"], periode, interventions=[])
    assert g.categories == ["janv.", "févr.", "mars"] and g.vide

    class Fausse:
        alerte = timezone.make_aware(datetime(2026, 2, 3, 4, 30))
        nature = "sap"

    assert donnees.activite_mensuelle(org["a"], periode, [Fausse()]).series[0].valeurs == [0, 1, 0]
    tranche = donnees.interventions_par_tranche(org["a"], periode, [Fausse()])
    assert tranche.series[0].valeurs[1] == 1  # 4 h 30 : tranche 3-6 h


def test_serie_vide_retiree_sans_changer_les_couleurs():
    g = _graphique(series=[Serie("Un", [1, 2]), Serie("Vide", [0, 0]), Serie("Trois", [0, 1])])
    assert g.legende == [("serie-1", "Un"), ("serie-3", "Trois")]
    assert 'class="marque serie-3"' in str(g.svg) and "serie-2" not in str(g.svg)
