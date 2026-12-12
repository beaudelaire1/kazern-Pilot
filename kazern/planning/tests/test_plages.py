"""P3 : plages de disponibilité (jour, nuit, libres, astreinte) et remplaçants limités aux disponibles."""

from datetime import datetime, time, timedelta

import pytest
from dateutil.relativedelta import relativedelta
from django.urls import reverse

from conftest import connecter
from kazern.core.temps import instant_local
from kazern.planning import confirmations, selectors, services
from kazern.planning.models import AffectationGarde, Disponibilite, Regime

from .conftest import MOIS, _planning

pytestmark = pytest.mark.django_db
AVANT = MOIS - relativedelta(months=2)  # saisie encore ouverte


def h(jour_decale: int, heure: int, minute: int = 0):
    return instant_local(MOIS + timedelta(days=jour_decale), time(heure, minute))


# --- Chevauchement : intervalles semi-ouverts [début, fin) ---------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "attendu"),
    [
        ((h(0, 7, 30), h(1, 7, 30)), (h(1, 7, 30), h(2, 7, 30)), False),  # bornes égales : bout à bout
        ((h(0, 7, 30), h(1, 7, 30)), (h(0, 7, 30), h(1, 7, 30)), True),  # identiques
        ((h(0, 7, 30), h(1, 7, 30)), (h(0, 10), h(0, 14)), True),  # inclusion
        ((h(0, 7, 30), h(1, 7, 30)), (h(0, 5), h(0, 8)), True),  # débordement avant
        ((h(0, 7, 30), h(1, 7, 30)), (h(1, 7), h(1, 9)), True),  # débordement après
        ((h(0, 19, 30), h(1, 7, 30)), (h(1, 7, 30), h(1, 19, 30)), False),  # nuit puis jour du lendemain
        ((h(0, 19, 30), h(1, 7, 30)), (h(1, 0), h(1, 2)), True),  # nuit qui passe minuit
        ((h(0, 19, 30), h(1, 7, 30)), (h(0, 7, 30), h(1, 7, 30)), True),  # nuit dans une garde 24 h
    ],
)
def test_chevauchement(a, b, attendu):
    assert services.chevauche(*a, *b) is attendu
    assert services.chevauche(*b, *a) is attendu  # symétrique


def test_couverture_par_plages_bout_a_bout():
    garde = (h(0, 7, 30), h(1, 7, 30))
    jour, nuit = (h(0, 7, 30), h(0, 19, 30)), (h(0, 19, 30), h(1, 7, 30))
    assert selectors.couvre([nuit, jour], *garde)  # ordre indifférent, bornes égales jointives
    assert not selectors.couvre([jour], *garde)
    assert not selectors.couvre([jour, (h(0, 20), h(1, 7, 30))], *garde)  # trou de 30 min
    assert selectors.couvre([(h(0, 6), h(1, 8))], *garde)


def test_natures_acceptees():
    assert selectors.natures_acceptees(Regime.ASTREINTE) == {"astreinte"}
    assert selectors.natures_acceptees(Regime.GARDE_POSTEE) == {"garde"}
    assert selectors.natures_acceptees(Regime.DISPONIBILITE) == {"garde", "astreinte"}


# --- Plages ---------------------------------------------------------------------------------------


def test_bornes_des_plages_jour_nuit_libre():
    releve = time(7, 30)
    assert services.bornes_plage(MOIS, "jour", releve) == (h(0, 7, 30), h(0, 19, 30))
    assert services.bornes_plage(MOIS, "nuit", releve) == (h(0, 19, 30), h(1, 7, 30))
    assert services.bornes_plage(MOIS, "libre", releve, time(22), time(6)) == (h(0, 22), h(1, 6))  # lendemain
    with pytest.raises(services.ErreurBloquante):
        services.bornes_plage(MOIS, "libre", releve)


def test_ajouter_plage_refuse_un_chevauchement_de_meme_nature(centre):
    agent, cis = centre["agents"][0], centre["cis"]
    services.ajouter_plage(agent, cis, MOIS, "nuit", aujourd_hui=AVANT)
    services.ajouter_plage(agent, cis, MOIS + timedelta(days=1), "jour", aujourd_hui=AVANT)  # bout à bout : accepté
    with pytest.raises(services.ErreurBloquante, match="chevauche"):
        services.ajouter_plage(agent, cis, MOIS, "libre", "garde", time(23), time(1), aujourd_hui=AVANT)
    # La même nuit en astreinte est une autre déclaration.
    services.ajouter_plage(agent, cis, MOIS, "nuit", "astreinte", aujourd_hui=AVANT)
    assert Disponibilite.objects.filter(agent=agent, modele__isnull=True).count() == 3


def test_apres_la_date_limite_on_se_declare_encore_mais_on_ne_retire_plus(centre, horloge):
    """Demande du 12/12 : même le jour même, le sapeur se déclare disponible pour ce qui n'est pas terminé."""
    agent, cis = centre["agents"][0], centre["cis"]
    horloge(datetime.combine(MOIS + timedelta(days=4), time(10, 0)))  # date limite passée, garde du jour en cours
    jour = MOIS + timedelta(days=4)
    plage = services.ajouter_plage(agent, cis, jour, "libre", heure_debut=time(11), heure_fin=time(19))
    assert services.basculer_disponibilite(agent, cis, centre["modele"], jour, True)  # garde 07:30 en cours
    with pytest.raises(services.ErreurBloquante, match="contactez votre chef de centre"):
        services.basculer_disponibilite(agent, cis, centre["modele"], jour, False)
    with pytest.raises(services.ErreurBloquante, match="contactez votre chef de centre"):
        services.supprimer_plage(agent, plage.pk)
    with pytest.raises(services.ErreurBloquante, match="terminée"):
        services.basculer_disponibilite(agent, cis, centre["modele"], jour - timedelta(days=2), True)


def test_page_des_disponibilites_apres_la_date_limite(client, centre, horloge):
    horloge(datetime.combine(MOIS + timedelta(days=4), time(10, 0)))
    connecter(client, centre["agents"][0].utilisateur)
    page = client.get(reverse("planning:disponibilites") + f"?cis={centre['cis'].pk}&mois={MOIS:%Y-%m}")
    contenu = page.content.decode()
    assert "vous pouvez encore vous déclarer disponible" in contenu
    assert "Ajouter la plage" in contenu


def test_plages_jour_et_nuit_couvrent_la_garde_24h(centre):
    planning = _planning(centre)
    creneau = planning.creneaux.order_by("debut").first()
    agent = centre["agents"][0]
    jour = creneau.debut.date()
    services.ajouter_plage(agent, centre["cis"], jour, "jour", aujourd_hui=AVANT)
    assert agent.id not in selectors.presences([creneau]).par_creneau[creneau.id]
    services.ajouter_plage(agent, centre["cis"], jour, "nuit", aujourd_hui=AVANT)
    assert agent.id in selectors.presences([creneau]).par_creneau[creneau.id]


def test_astreinte_ne_vaut_pas_garde_postee(centre):
    planning = _planning(centre)
    creneau = planning.creneaux.order_by("debut").first()
    assert creneau.regime == Regime.GARDE_POSTEE
    agent = centre["agents"][0]
    services.basculer_disponibilite(
        agent, centre["cis"], centre["modele"], creneau.debut.date(), True, AVANT, nature="astreinte"
    )
    assert agent.id not in selectors.presences([creneau]).par_creneau[creneau.id]


# --- Remplaçants ----------------------------------------------------------------------------------


def test_remplacants_seulement_disponibles_sans_chevauchement(centre):
    planning = _planning(centre)
    creneaux = list(planning.creneaux.order_by("debut")[:2])
    creneau, suivant = creneaux
    a, b, c, d = centre["agents"][:4]
    for agent in (a, b, c):
        services.basculer_disponibilite(agent, centre["cis"], centre["modele"], creneau.debut.date(), True, AVANT)
    # c est déjà affecté sur la même garde (autre poste) : chevauchement.
    services.affecter(creneau, centre["engin"], centre["postes"][1], c, centre["chef"])
    # b est affecté sur la garde suivante, bout à bout : ce n'est pas un chevauchement.
    services.affecter(suivant, centre["engin"], centre["postes"][0], b, centre["chef"], justification="test")
    proposes = [agent for agent, _, _ in confirmations.remplacants(creneau, centre["engin"], centre["postes"][0])]
    assert a in proposes and b in proposes
    assert c not in proposes  # déjà sur la garde
    assert d not in proposes  # aucune disponibilité déclarée
    assert AffectationGarde.objects.filter(agent=c, creneau=creneau).exists()


# --- Écran ----------------------------------------------------------------------------------------


def test_ecran_plages(client, centre, settings):
    agent = centre["agents"][0]
    connecter(client, agent.utilisateur)
    url = reverse("planning:disponibilites")
    reponse = client.get(url, {"cis": centre["cis"].pk, "mois": f"{MOIS:%Y-%m}", "nature": "astreinte"})
    assert reponse.status_code == 200
    html = reponse.content.decode()
    assert "Plages de jour, de nuit ou aux heures choisies" in html
    assert 'aria-current="page"><svg' in html  # onglet de nature actif
    assert 'name="nature" value="astreinte"' in html  # les boutons de la grille déclarent l'astreinte


def test_ajout_et_retrait_de_plage_par_l_ecran(client, centre, monkeypatch):
    from kazern.planning import services as module

    monkeypatch.setattr(module, "saisie_ouverte", lambda *a, **k: True)
    agent = centre["agents"][0]
    connecter(client, agent.utilisateur)
    reponse = client.post(
        reverse("planning:ajouter_plage"),
        {
            "cis": centre["cis"].pk,
            "jour": f"{MOIS:%Y-%m-%d}",
            "type": "libre",
            "heure_debut": "20:00",
            "heure_fin": "06:00",
            "nature": "astreinte",
        },
    )
    assert reponse.status_code == 302
    plage = Disponibilite.objects.get(agent=agent, modele__isnull=True)
    assert plage.nature == "astreinte" and plage.fin - plage.debut == timedelta(hours=10)
    assert client.post(reverse("planning:supprimer_plage", args=[plage.pk])).status_code == 302
    assert not Disponibilite.objects.filter(pk=plage.pk).exists()
    # La plage d'un autre agent est introuvable.
    autre = services.ajouter_plage(centre["agents"][1], centre["cis"], MOIS, "jour")
    assert client.post(reverse("planning:supprimer_plage", args=[autre.pk])).status_code == 404


def test_chevauchement_ignore_le_fuseau():
    """Les bornes sont des instants UTC : une nuit qui traverse minuit reste un seul intervalle."""
    debut = datetime(2026, 3, 1, 23, 30, tzinfo=None)
    assert services.chevauche(debut, debut + timedelta(hours=8), debut + timedelta(hours=7), debut + timedelta(hours=9))


def test_libre_aujourd_hui_depuis_n_importe_quel_mois(client, centre, horloge):
    """Demande du 12/12 : même en affichant le mois suivant (page par défaut), le sapeur se déclare libre
    pour la garde du jour en cours, et la date du jour reste permise dans les plages."""
    jour = MOIS + timedelta(days=4)
    horloge(datetime.combine(jour, time(11, 20)))
    agent = centre["agents"][0]
    connecter(client, agent.utilisateur)
    page = client.get(reverse("planning:disponibilites"), {"cis": centre["cis"].pk})
    assert page.context["mois"] == MOIS + relativedelta(months=1)
    (case,) = page.context["aujourdhui"]  # la garde d'hier est finie, celle du jour est en cours
    assert case["jour"] == jour and case["en_cours"] and case["modifiable"] and not case["dispo"]
    contenu = page.content.decode()
    assert "Libre aujourd&#x27;hui en cas de besoin" in contenu or "Libre aujourd'hui en cas de besoin" in contenu
    assert f'min="{jour:%Y-%m-%d}"' in contenu
    reponse = client.post(
        reverse("planning:basculer_disponibilite"),
        {"modele": centre["modele"].pk, "jour": f"{jour:%Y-%m-%d}", "dispo": "1", "nature": "garde"},
        HTTP_HX_REQUEST="true",
    )
    assert reponse.status_code == 200 and 'aria-pressed="true"' in reponse.content.decode()
    assert Disponibilite.objects.filter(agent=agent, jour=jour, modele=centre["modele"]).exists()
    assert client.get(reverse("planning:disponibilites")).context["aujourdhui"][0]["dispo"]
