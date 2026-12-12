"""Fiches de vérification : versions, planification, synchronisation hors ligne, suites (spec 10, 21.5, 21.6)."""

import json
import uuid
from datetime import date, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import connecter
from kazern.comptes.models import Role
from kazern.core.temps import instant_local
from kazern.materiel.models import Anomalie, Article, DotationType, Engin, PosteArmement, TypeEngin
from kazern.notifications.models import Notification
from kazern.personnel.models import Aptitude
from kazern.planning.models import AffectationGarde, Creneau, ModeleCreneau, Planning
from kazern.verifications import services
from kazern.verifications.models import Conflit, Fiche, Periodicite, Planification, VersionGabarit

SIGNATURE = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


@pytest.fixture
def base(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    poste = PosteArmement.objects.create(type_engin=type_engin, libelle="Chef d'agrès", fonction="chef_agres")
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    o2 = Article.objects.create(sdis=org["sdis"], code="O2", libelle="Bouteille O2")
    DotationType.objects.create(type_engin=type_engin, article=o2, quantite=3, emplacement="Cellule")
    structure = {
        "sections": [
            {
                "id": "s1",
                "titre": "Cabine",
                "elements": [
                    {"id": "gyro", "libelle": "Gyrophares", "type": "etat", "critique": True},
                    {"id": "feux", "libelle": "Feux", "type": "etat", "critique": False},
                ],
            },
            {
                "id": "s2",
                "titre": "Cellule",
                "elements": [
                    {"id": "o2", "libelle": "Bouteilles O2", "type": "quantite", "article": o2.pk, "attendu": 2},
                    {"id": "pression", "libelle": "Pression", "type": "valeur", "min": 150, "unite": "bar"},
                    {"id": "note", "libelle": "Remarques", "type": "texte"},
                ],
            },
        ]
    }
    gabarit = services.creer_gabarit(org["sdis"], "Prise de garde", type_engin=type_engin, structure=structure)
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    services.publier(gabarit.brouillon(), chef)
    chef_garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis)
    u_agres = fabrique.utilisateur(Role.AGENT, cis=cis)
    agres = fabrique.agent(cis, utilisateur=u_agres)
    Aptitude.objects.create(agent=agres, statut="apte", decide_le=date(2024, 1, 1), saisi_par=chef)
    return {
        "cis": cis,
        "engin": engin,
        "gabarit": gabarit,
        "poste": poste,
        "chef": chef,
        "chef_garde": chef_garde,
        "agres": agres,
        "u_agres": u_agres,
        "o2": o2,
    }


def _garde_du_jour(base, jour):
    modele = ModeleCreneau.objects.create(
        cis=base["cis"], libelle="24 h", code="24H", heure_debut=time(7, 30), duree_heures=24
    )
    planning = Planning.objects.create(cis=base["cis"], mois=jour.replace(day=1), etat=Planning.Etat.PUBLIE)
    debut = instant_local(jour, time(7, 30))
    creneau = Creneau.objects.create(
        planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=24), regime=modele.regime
    )
    creneau.engins.add(base["engin"])
    AffectationGarde.objects.create(
        creneau=creneau,
        engin=base["engin"],
        poste=base["poste"],
        agent=base["agres"],
        debut=creneau.debut,
        fin=creneau.fin,
        regime=modele.regime,
    )
    return creneau


def _payload(fiche, **reponses):
    valeurs = {
        "gyro": {"etat": "ok"},
        "feux": {"etat": "ok"},
        "o2": {"valeur": "3"},
        "pression": {"valeur": "180"},
    }
    valeurs.update(reponses)
    return {
        "saisie": str(uuid.uuid4()),
        "fiche": str(fiche.uid),
        "version": fiche.version_id,
        "reponses": valeurs,
        "signature": SIGNATURE,
        "debut": (timezone.now() - timedelta(minutes=10)).isoformat(),
        "fin": timezone.now().isoformat(),
    }


def _sync(donnees, utilisateur):
    return services.synchroniser(donnees, utilisateur, peut_saisir=lambda _: True)


# --- Versions -------------------------------------------------------------------------------


def test_version_publiee_figee_et_fiche_inchangee(base):
    gabarit = base["gabarit"]
    v1 = gabarit.version_publiee()
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=gabarit)
    v1.structure["sections"][0]["titre"] = "Modifié"
    with pytest.raises(ValidationError):
        v1.save()
    brouillon = services.brouillon_modifiable(gabarit)
    assert brouillon.numero == 2 and brouillon.brouillon
    services.ajouter_section(brouillon, "Nouvelle")
    services.enregistrer_element(brouillon, brouillon.sections()[-1]["id"], {"libelle": "Extincteur", "type": "etat"})
    services.publier(brouillon, base["chef"])
    fiche.refresh_from_db()
    assert fiche.version_id == v1.pk
    assert VersionGabarit.objects.get(pk=v1.pk).structure["sections"][0]["titre"] == "Cabine"
    # Une fiche pas encore commencée passe sur la nouvelle version.
    services.actualiser_version(fiche)
    assert fiche.version.numero == 2


def test_publier_refuse_une_structure_vide(base, org):
    gabarit = services.creer_gabarit(org["sdis"], "Vide")
    with pytest.raises(ValidationError):
        services.publier(gabarit.brouillon(), base["chef"])


def test_concepteur_deplacer_et_supprimer(base):
    brouillon = services.brouillon_modifiable(base["gabarit"])
    services.deplacer(brouillon, "s1", 1, "gyro")
    assert [e["id"] for e in brouillon.sections()[0]["elements"]] == ["feux", "gyro"]
    services.deplacer(brouillon, "s2", -1)
    assert brouillon.sections()[0]["id"] == "s2"
    services.supprimer(brouillon, "s1", "feux")
    assert [e["id"] for e in brouillon.elements()] == ["o2", "pression", "note", "gyro"]


# --- Planification et assignation -------------------------------------------------------------


def test_planifier_prise_de_garde_assigne_le_chef_d_agres(base):
    jour = timezone.localdate()
    _garde_du_jour(base, jour)
    Planification.objects.create(gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.PRISE_DE_GARDE)
    assert services.planifier(jour, base["cis"]) == 1
    assert services.planifier(jour, base["cis"]) == 0  # rejouable
    fiche = Fiche.objects.get()
    assert fiche.assignee_a == base["agres"]
    assert fiche.attendus == {"o2": 3}  # attendu repris de la dotation de l'engin


def test_planifier_hebdomadaire_seulement_le_bon_jour(base):
    jour = timezone.localdate()
    Planification.objects.create(
        gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.HEBDOMADAIRE, jour_semaine=jour.weekday()
    )
    assert services.planifier(jour) == 1
    assert services.planifier(jour + timedelta(days=1)) == 0


# --- Synchronisation et suites ---------------------------------------------------------------


def test_saisie_conforme_puis_rejouee(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(fiche)
    assert _sync(donnees, base["u_agres"]).etat == "enregistree"
    assert _sync(donnees, base["u_agres"]).etat == "deja"
    fiche.refresh_from_db()
    assert fiche.signee and fiche.nb_non_conformes == 0 and fiche.duree_minutes == 10
    assert not Anomalie.objects.exists()


def test_fiche_signee_jamais_modifiee(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    _sync(_payload(fiche), base["u_agres"])
    fiche.refresh_from_db()
    fiche.reponses["feux"] = {"etat": "nok"}
    with pytest.raises(ValidationError):
        fiche.save()


def test_nok_ouvre_anomalie_et_critique_propose_indisponibilite(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(
        fiche,
        gyro={"etat": "nok", "commentaire": "Gyrophare avant HS"},
        o2={"valeur": "2"},
        pression={"valeur": "120"},
    )
    _sync(donnees, base["u_agres"])
    anomalies = Anomalie.objects.order_by("titre")
    assert anomalies.count() == 3
    assert anomalies.filter(priorite=Anomalie.Priorite.CRITIQUE).count() == 1
    base["engin"].refresh_from_db()
    assert "Gyrophares" in base["engin"].indisponibilite_proposee
    assert base["engin"].statut == "en_service"  # proposée seulement : le chef de garde décide
    alerte = Notification.objects.get(destinataire=base["chef_garde"], categorie="materiel", critique=True)
    assert "indisponibilité proposée" in alerte.titre
    # Rejouer la synchronisation ne duplique rien.
    _sync(donnees, base["u_agres"])
    assert Anomalie.objects.count() == 3


def test_saisie_incomplete_ou_non_signee_refusee(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(fiche)
    del donnees["reponses"]["feux"]
    with pytest.raises(ValidationError):
        _sync(donnees, base["u_agres"])
    donnees = _payload(fiche)
    donnees["signature"] = ""
    with pytest.raises(ValidationError):
        _sync(donnees, base["u_agres"])
    fiche.refresh_from_db()
    assert fiche.statut == Fiche.Statut.A_FAIRE


def test_double_saisie_hors_ligne_conservee_en_conflit(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    _sync(_payload(fiche), base["u_agres"])
    seconde = _payload(fiche, feux={"etat": "nok"})
    assert _sync(seconde, base["chef_garde"]).etat == "conflit"
    assert _sync(seconde, base["chef_garde"]).etat == "conflit"
    conflit = Conflit.objects.get()
    assert not Anomalie.objects.exists()
    services.arbitrer(conflit, Conflit.Statut.AJOUTEE, base["chef"])
    conflit.refresh_from_db()
    assert conflit.fiche_creee.signee and conflit.fiche_creee.nb_non_conformes == 1
    assert Fiche.objects.filter(statut=Fiche.Statut.SIGNEE).count() == 2


def test_saisie_directe_sans_fiche_prevue(base):
    """Accès par QR code hors ligne : la fiche est créée à la synchronisation."""
    fiche = Fiche(uid=uuid.uuid4(), version=base["gabarit"].version_publiee(), engin=base["engin"])
    donnees = _payload(fiche)
    donnees["engin"] = base["engin"].pk
    resultat = _sync(donnees, base["u_agres"])
    assert resultat.etat == "enregistree" and resultat.fiche.engin == base["engin"]
    assert resultat.fiche.attendus == {"o2": 3}


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.integers(0, 2), min_size=1, max_size=6))
def test_propriete_synchronisation_rejouable_sans_doublon(base, ordre):
    """Spec 21.6 : quel que soit l'ordre des renvois, une saisie = une fiche signée, des anomalies uniques."""
    Anomalie.objects.all().delete()
    Conflit.objects.all().delete()
    Fiche.objects.all().delete()
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    envois = [_payload(fiche, feux={"etat": "nok"}), _payload(fiche), _payload(fiche, o2={"valeur": "0"})]
    for i in ordre:
        _sync(envois[i], base["u_agres"])
    premier = envois[ordre[0]]
    fiche.refresh_from_db()
    assert str(fiche.saisie_uid) == premier["saisie"]
    assert Conflit.objects.count() == len(set(ordre)) - 1
    assert Anomalie.objects.count() == fiche.nb_non_conformes


def test_relances(base):
    jour = timezone.localdate()
    _garde_du_jour(base, jour)
    Planification.objects.create(gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.PRISE_DE_GARDE)
    services.planifier(jour)
    fiche = Fiche.objects.get()
    apres = fiche.echeance + timedelta(minutes=5)
    assert services.relancer(apres) == 1
    assert Notification.objects.filter(destinataire=base["u_agres"], categorie="verification").exists()
    assert services.relancer(apres) == 0  # trop tôt pour prévenir le chef de garde
    assert services.relancer(fiche.echeance + timedelta(hours=3)) >= 1
    assert Notification.objects.filter(destinataire=base["chef_garde"], categorie="verification").exists()


def test_suivi(base):
    jour = timezone.localdate()
    f1 = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    _sync(_payload(f1, feux={"etat": "nok"}), base["u_agres"])
    ligne = services.suivi(base["cis"], jour, jour)[0]
    assert (ligne.attendues, ligne.realisees, ligne.non_conformes, ligne.taux) == (2, 1, 1, 50)


# --- Vues ------------------------------------------------------------------------------------


def test_synchro_par_http_et_perimetre(client, base, fabrique, org, horloge):
    # En pleine garde (relève à 07:30) : la saisie n'est ouverte qu'à l'agent de garde.
    horloge(datetime.combine(timezone.localdate(), time(10, 0)))
    jour = timezone.localdate()
    _garde_du_jour(base, jour)
    Planification.objects.create(gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.PRISE_DE_GARDE)
    connecter(client, base["u_agres"])
    assert client.get(reverse("verifications:a_faire")).status_code == 200
    fiche = Fiche.objects.get()
    assert client.get(reverse("verifications:saisie", args=[fiche.uid])).status_code == 200
    url = reverse("verifications:synchro")
    incomplet = _payload(fiche)
    incomplet["reponses"] = {}
    assert client.post(url, json.dumps(incomplet), content_type="application/json").status_code == 422
    reponse = client.post(url, json.dumps(_payload(fiche)), content_type="application/json")
    assert reponse.status_code == 200 and reponse.json()["etat"] == "enregistree"
    assert client.get(reverse("verifications:fiche", args=[fiche.uid])).status_code == 200
    # Un agent d'un autre centre ne voit ni ne saisit la fiche.
    intrus = fabrique.utilisateur(Role.CHEF_AGRES, cis=org["b"])
    connecter(client, intrus)
    assert client.get(reverse("verifications:fiche", args=[fiche.uid])).status_code == 403
    autre = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    reponse = client.post(url, json.dumps(_payload(autre)), content_type="application/json")
    assert reponse.status_code == 422
    autre.refresh_from_db()
    assert autre.statut == Fiche.Statut.A_FAIRE


def test_ecrans_cadres(client, base, fabrique):
    # Le chef de centre pilote : il n'accède à aucun écran de vérification (P6.1).
    connecter(client, base["chef"])
    for nom in ("verifications:a_faire", "verifications:suivi", "verifications:gabarits"):
        assert client.get(reverse(nom)).status_code == 403, nom
    assert client.get(reverse("verifications:engin", args=[base["engin"].pk])).status_code == 403
    referent = fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=base["engin"].cis)
    connecter(client, referent)
    for nom in ("verifications:suivi", "verifications:conflits", "verifications:gabarits"):
        assert client.get(reverse(nom)).status_code == 200, nom
    url = reverse("verifications:concepteur", args=[base["gabarit"].pk])
    assert client.get(url).status_code == 200
    action = reverse("verifications:concepteur_action", args=[base["gabarit"].pk])
    client.post(action, {"action": "ajouter_section", "titre": "Coffres"})
    brouillon = base["gabarit"].brouillon()
    section = brouillon.sections()[-1]["id"]
    client.post(
        action,
        {
            "action": "enregistrer_element",
            "section": section,
            "nouveau-libelle": "Extincteur",
            "nouveau-type": "etat",
            "nouveau-critique": "on",
        },
    )
    brouillon.refresh_from_db()
    assert brouillon.sections()[-1]["elements"][0]["critique"] is True
    client.post(action, {"action": "publier"})
    assert base["gabarit"].version_publiee().numero == 2
    assert client.get(url).status_code == 200
    # Le référent n'est pas de garde : pas de saisie, retour à l'engin avec le motif.
    assert client.get(reverse("verifications:engin", args=[base["engin"].pk])).status_code == 302
    # Un agent ne conçoit pas de gabarit.
    connecter(client, base["u_agres"])
    assert client.get(reverse("verifications:gabarits")).status_code == 403



def test_rejeu_autorise_avant_tout_retour(client, base, fabrique, org):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(fiche, feux={"etat": "nok"})
    assert _sync(donnees, base["u_agres"]).etat == "enregistree"
    intrus = fabrique.utilisateur(Role.AGENT, cis=org["b"])
    with pytest.raises(ValidationError):
        _sync(donnees, intrus)
    with pytest.raises(ValidationError):
        _sync(donnees, base["chef_garde"])
    with pytest.raises(ValidationError):
        services.synchroniser(donnees, base["u_agres"], peut_saisir=lambda _: False)
    connecter(client, intrus)
    reponse = client.post(reverse("verifications:synchro"), json.dumps(donnees), content_type="application/json")
    assert reponse.status_code == 422
    assert set(reponse.json()) == {"erreur"}
    assert Anomalie.objects.count() == 1


def test_meme_cle_contenu_different_refuse(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(fiche)
    _sync(donnees, base["u_agres"])
    modifiees = donnees | {"signature": "", "reponses": {}}
    with pytest.raises(ValidationError):
        _sync(modifiees, base["u_agres"])
    assert _sync(donnees, base["u_agres"]).etat == "deja"
    assert not Conflit.objects.exists()


@pytest.mark.parametrize("incompatibilite", ["type", "cis", "sdis", "archive", "ancienne_version"])
def test_saisie_ponctuelle_gabarit_incompatible(base, org, incompatibilite):
    from kazern.organisation.models import SDIS

    gabarit = base["gabarit"]
    if incompatibilite == "type":
        gabarit.type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="AUTRE", libelle="Autre")
    elif incompatibilite == "cis":
        gabarit.cis = org["b"]
    elif incompatibilite == "sdis":
        gabarit.sdis = SDIS.objects.create(code="999", nom="Autre SDIS")
    elif incompatibilite == "archive":
        gabarit.actif = False
    gabarit.save()
    version = gabarit.version_publiee()
    if incompatibilite == "ancienne_version":
        services.publier(services.brouillon_modifiable(gabarit), base["chef"])
    fiche = Fiche(uid=uuid.uuid4(), version=version, engin=base["engin"])
    donnees = _payload(fiche) | {"engin": base["engin"].pk}
    with pytest.raises(ValidationError):
        _sync(donnees, base["u_agres"])
    assert not Fiche.objects.exists()


def test_conflit_rejeu_et_arbitrage_conservent_la_cle(base, fabrique, org):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    _sync(_payload(fiche), base["u_agres"])
    seconde = _payload(fiche, feux={"etat": "nok"})
    assert _sync(seconde, base["chef_garde"]).etat == "conflit"
    with pytest.raises(ValidationError):
        _sync(seconde, base["u_agres"])
    with pytest.raises(ValidationError):
        _sync(seconde | {"signature": ""}, base["chef_garde"])
    conflit = Conflit.objects.get()
    intrus = fabrique.utilisateur(Role.CHEF_GARDE, cis=org["b"])
    with pytest.raises(ValidationError):
        services.arbitrer(conflit, Conflit.Statut.AJOUTEE, intrus)
    services.arbitrer(conflit, Conflit.Statut.AJOUTEE, base["chef_garde"])
    conflit.refresh_from_db()
    assert str(conflit.saisie_uid) == seconde["saisie"]
    assert _sync(seconde, base["chef_garde"]).etat == "conflit"
    assert Fiche.objects.count() == 2
    assert Conflit.objects.count() == 1
    assert Anomalie.objects.count() == 1



@pytest.mark.django_db(transaction=True)
def test_rejeu_concurrent_ponctuel_ne_cree_qu_une_fiche(base):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.contrib.auth import get_user_model
    from django.db import connections

    fiche = Fiche(uid=uuid.uuid4(), version=base["gabarit"].version_publiee(), engin=base["engin"])
    donnees = _payload(fiche, feux={"etat": "nok"}) | {"engin": base["engin"].pk}
    compte_id = base["u_agres"].pk
    barriere = Barrier(2, timeout=15)

    def envoyer():
        try:
            utilisateur = get_user_model().objects.get(pk=compte_id)
            barriere.wait()
            return _sync(donnees, utilisateur).etat
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(envoyer), pool.submit(envoyer)
        assert sorted([a.result(timeout=30), b.result(timeout=30)]) == ["deja", "enregistree"]
    assert Fiche.objects.count() == 1
    assert Anomalie.objects.count() == 1
    assert not Conflit.objects.exists()


def test_rejeu_historique_sans_empreinte_refuse(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    donnees = _payload(fiche)
    _sync(donnees, base["u_agres"])
    Fiche.objects.filter(pk=fiche.pk).update(empreinte_saisie="")
    with pytest.raises(ValidationError):
        _sync(donnees, base["u_agres"])


def test_fiche_annulee_pas_de_conflit(base):
    fiche = services.fiche_ponctuelle(base["engin"], gabarit=base["gabarit"])
    fiche.statut = Fiche.Statut.ANNULEE
    fiche.save(update_fields=["statut"])
    with pytest.raises(ValidationError):
        _sync(_payload(fiche), base["u_agres"])
    assert not Conflit.objects.exists()
