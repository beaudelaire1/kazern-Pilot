"""T41 (RF-13) : une fiche signée pendant la garde mais reçue après attend la validation du chef de garde."""

from datetime import date, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from conftest import connecter, envoyer_saisie
from kazern.comptes.models import Role
from kazern.core.temps import instant_local
from kazern.materiel.models import Anomalie
from kazern.notifications.models import Notification
from kazern.planning.models import AffectationGarde, Creneau
from kazern.verifications import services
from kazern.verifications.models import Conflit, Fiche, Periodicite, Planification

from .test_verifications import _garde_du_jour, _payload
from .test_verifications import base as base  # fixture partagée

JOUR = date(2026, 12, 10)
SIGNATURE_A = instant_local(JOUR, time(10, 0))  # en pleine garde (07:30 → 07:30 le lendemain)
APRES = datetime(2026, 12, 11, 9, 0)  # la garde est finie depuis 1 h 30


@pytest.fixture
def le_jour_de_garde(horloge):
    """Avant `base` : les habilitations commencent le jour de leur création."""
    horloge(datetime.combine(JOUR, time(10, 0)))


@pytest.fixture
def garde(le_jour_de_garde, base, horloge):
    """L'agent a signé à 10 h ; il est maintenant 9 h le lendemain, sa garde est finie."""
    creneau = _garde_du_jour(base, JOUR)
    Planification.objects.create(gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.PRISE_DE_GARDE)
    services.planifier(JOUR, base["cis"])
    horloge(APRES)
    return base | {"creneau": creneau, "fiche": Fiche.objects.get()}


def _tardive(fiche, signee_le=SIGNATURE_A, **reponses):
    return _payload(fiche, **reponses) | {
        "debut": (signee_le - timedelta(minutes=10)).isoformat(),
        "fin": signee_le.isoformat(),
        "hors_ligne": True,
    }


def _envoyer(client, garde, donnees):
    connecter(client, garde["u_agres"])
    return envoyer_saisie(client, donnees)


def _decider(client, conflit, decision, par):
    connecter(client, par)
    return client.post(reverse("verifications:arbitrer", args=[conflit.pk]), {"decision": decision}, follow=True)


def test_signalee_sans_rien_enregistrer_puis_validee(client, garde):
    donnees = _tardive(garde["fiche"], gyro={"etat": "nok", "commentaire": "Ampoule grillée"})
    reponse = _envoyer(client, garde, donnees)
    assert reponse.status_code == 200 and reponse.json()["etat"] == "a_valider"
    assert _envoyer(client, garde, donnees).json()["etat"] == "a_valider"  # réponse perdue : rejeu sans effet
    conflit = Conflit.objects.get()
    garde["fiche"].refresh_from_db()
    assert garde["fiche"].statut == Fiche.Statut.A_FAIRE
    assert not Anomalie.objects.exists()
    notification = Notification.objects.get(destinataire=garde["chef_garde"], titre__contains="à valider")
    assert notification.critique and "1 non-conformité" in notification.message
    page = client.get(reverse("verifications:fiche", args=[garde["fiche"].uid])).content.decode()
    assert "En attente du chef de garde" in page
    assert services.relancer() == 0

    connecter(client, garde["chef_garde"])
    assert "reçue après la garde" in client.get(reverse("verifications:a_faire")).content.decode()
    page = client.get(reverse("verifications:conflits")).content.decode()
    assert "Ampoule grillée" in page and "Valider la vérification" in page

    _decider(client, conflit, "validee", garde["chef_garde"])
    conflit.refresh_from_db()
    garde["fiche"].refresh_from_db()
    assert conflit.statut == Conflit.Statut.VALIDEE and conflit.arbitre_par == garde["chef_garde"]
    assert garde["fiche"].signee and garde["fiche"].auteur == garde["u_agres"]
    assert garde["fiche"].fin == SIGNATURE_A and garde["fiche"].signee_le > SIGNATURE_A
    assert Anomalie.objects.count() == 1
    assert Notification.objects.filter(destinataire=garde["u_agres"], titre__contains="validée").exists()
    page = client.get(reverse("verifications:fiche", args=[garde["fiche"].uid])).content.decode()
    assert "validée par" in page
    assert _envoyer(client, garde, donnees).json()["etat"] == "a_valider"
    assert Fiche.objects.count() == 1


def test_refusee_la_fiche_prevue_reste_a_faire(client, garde):
    _envoyer(client, garde, _tardive(garde["fiche"]))
    _decider(client, Conflit.objects.get(), "refusee", garde["chef_garde"])
    garde["fiche"].refresh_from_db()
    assert garde["fiche"].statut == Fiche.Statut.A_FAIRE
    assert Notification.objects.filter(destinataire=garde["u_agres"], titre__contains="refusée").exists()


@pytest.mark.parametrize(("decision", "statut"), [("refusee", "annulee"), ("validee", "signee")])
def test_verification_ponctuelle(client, garde, decision, statut):
    """Vérification par QR code sans réseau : aucune fiche n'existait avant la réception."""
    import uuid

    ponctuelle = Fiche(uid=uuid.uuid4(), version=garde["gabarit"].version_publiee(), engin=garde["engin"])
    donnees = _tardive(ponctuelle) | {"engin": garde["engin"].pk}
    assert _envoyer(client, garde, donnees).json()["etat"] == "a_valider"
    fiche = Fiche.objects.get(uid=ponctuelle.uid)
    assert fiche.prevue_le == JOUR
    _decider(client, Conflit.objects.get(), decision, garde["chef_garde"])
    fiche.refresh_from_db()
    assert fiche.statut == statut


def test_nouvelle_version_publiee_pendant_l_attente(client, garde):
    _envoyer(client, garde, _tardive(garde["fiche"]))
    services.publier(services.brouillon_modifiable(garde["gabarit"]), garde["chef"])
    garde["fiche"].refresh_from_db()
    services.actualiser_version(garde["fiche"])
    _decider(client, Conflit.objects.get(), "validee", garde["chef_garde"])
    garde["fiche"].refresh_from_db()
    assert garde["fiche"].signee


def test_seul_un_autre_chef_de_garde_decide(client, garde, fabrique, org):
    _envoyer(client, garde, _tardive(garde["fiche"]))
    conflit = Conflit.objects.get()
    for role, cis in ((Role.REFERENT_MATERIEL, org["a"]), (Role.CHEF_GARDE, org["b"]), (Role.AGENT, org["a"])):
        with pytest.raises(ValidationError):
            services.arbitrer(conflit, "validee", fabrique.utilisateur(role, cis=cis))
    Conflit.objects.update(auteur=garde["chef_garde"])
    with pytest.raises(ValidationError, match="un autre chef de garde"):
        services.arbitrer(conflit, "validee", garde["chef_garde"])
    Conflit.objects.update(auteur=garde["u_agres"])
    for decision in ("ajoutee", "ecartee", "a_arbitrer"):
        with pytest.raises(ValidationError, match="Décision inconnue"):
            services.arbitrer(conflit, decision, garde["chef_garde"])
    services.arbitrer(conflit, "validee", garde["chef_garde"])
    with pytest.raises(ValidationError, match="déjà reçu une décision"):
        services.arbitrer(conflit, "refusee", garde["chef_garde"])


def test_heure_declaree_hors_de_toute_garde_refusee(client, garde):
    """L'heure de l'appareil ne vaut que si la feuille de garde la confirme."""
    for instant in (
        SIGNATURE_A - timedelta(days=2),  # pas de garde ce jour-là
        timezone.now() - timedelta(minutes=5),  # signée après la garde
        timezone.now() + timedelta(days=1),  # horloge dans le futur
    ):
        assert _envoyer(client, garde, _tardive(garde["fiche"], instant)).status_code == 422
    assert _envoyer(client, garde, _tardive(garde["fiche"]) | {"fin": None}).status_code == 422
    assert not Conflit.objects.exists()


def test_agent_absent_de_la_feuille_ou_inapte_refuse(client, garde, fabrique):
    collegue = fabrique.utilisateur(Role.AGENT, cis=garde["cis"])
    fabrique.agent(garde["cis"], utilisateur=collegue)
    connecter(client, collegue)
    assert envoyer_saisie(client, _tardive(garde["fiche"])).status_code == 422
    garde["agres"].aptitudes.update(statut="inapte_temp")
    assert _envoyer(client, garde, _tardive(garde["fiche"])).status_code == 422
    assert not Conflit.objects.exists()


def test_collegue_a_signe_entre_temps_les_deux_fiches_sont_gardees(client, garde):
    _envoyer(client, garde, _tardive(garde["fiche"]))
    services.synchroniser(_payload(garde["fiche"]), garde["chef_garde"], peut_saisir=lambda _: True)
    _decider(client, Conflit.objects.get(), "validee", garde["chef_garde"])
    assert Fiche.objects.filter(statut=Fiche.Statut.SIGNEE).count() == 2


def _garde_suivante(garde, debut):
    c = garde["creneau"]
    suivante = Creneau.objects.create(
        planning=c.planning, modele=c.modele, debut=debut, fin=debut + timedelta(hours=24), regime=c.regime
    )
    AffectationGarde.objects.create(
        creneau=suivante,
        engin=garde["engin"],
        poste=garde["poste"],
        agent=garde["agres"],
        debut=suivante.debut,
        fin=suivante.fin,
        regime=c.regime,
    )


def test_gardes_enchainees_enregistree_directement(client, garde):
    _garde_suivante(garde, garde["creneau"].fin)
    assert _envoyer(client, garde, _tardive(garde["fiche"])).json()["etat"] == "enregistree"


def test_recue_pendant_une_garde_ulterieure_attend_aussi(client, garde, horloge):
    _garde_suivante(garde, garde["creneau"].fin + timedelta(hours=5))
    horloge(datetime(2026, 12, 11, 13, 0))
    assert _envoyer(client, garde, _tardive(garde["fiche"])).json()["etat"] == "a_valider"


@pytest.mark.parametrize("de_nouveau_de_garde", [False, True])
def test_refusee_plus_de_12_h_apres_la_garde(client, garde, horloge, de_nouveau_de_garde):
    """La garde finit à 7 h 30 : acceptée jusqu'à 19 h 30, puis refusée d'office."""
    if de_nouveau_de_garde:
        _garde_suivante(garde, garde["creneau"].fin + timedelta(hours=5))
    a_temps = _tardive(garde["fiche"])
    horloge(datetime(2026, 12, 11, 19, 25))
    assert _envoyer(client, garde, a_temps).json()["etat"] == "a_valider"
    horloge(datetime(2026, 12, 11, 19, 35))
    reponse = _envoyer(client, garde, _tardive(garde["fiche"]))
    assert reponse.status_code == 422 and "plus de 12 h" in reponse.json()["erreur"]
    assert _envoyer(client, garde, a_temps).json()["etat"] == "a_valider"  # reçue à temps, renvoyée plus tard
    _decider(client, Conflit.objects.get(), "validee", garde["chef_garde"])  # le chef n'est pas tenu par ce délai
    garde["fiche"].refresh_from_db()
    assert garde["fiche"].signee
