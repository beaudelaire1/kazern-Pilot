"""Registre, main courante et rapports d'intervention (spec 7.1, 7.4, 8, 20.2)."""

from datetime import datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.comptes.models import Role
from kazern.materiel import services as materiel
from kazern.materiel.models import Anomalie, Article, Emplacement, Engin, Mouvement, TypeEngin
from kazern.notifications.models import Notification
from kazern.registre import services
from kazern.registre.forms import FormulaireIntervention
from kazern.registre.models import EvenementMainCourante, Intervention, MaterielRapport, Rapport, Victime


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    compresses = Article.objects.create(sdis=org["sdis"], code="C", libelle="Compresses")
    collier = Article.objects.create(sdis=org["sdis"], code="K", libelle="Collier cervical")
    sac = Emplacement.objects.create(cis=cis, engin=engin, libelle="Sac")
    materiel.enregistrer_mouvement(nature=Mouvement.Nature.ENTREE, article=compresses, quantite=20, destination=sac)
    chef_garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis)
    agent = fabrique.agent(cis)
    return {
        "cis": cis,
        "engin": engin,
        "compresses": compresses,
        "collier": collier,
        "sac": sac,
        "chef_garde": chef_garde,
        "agent": agent,
    }


def _intervention(centre, numero="973-1", alerte=None, **champs):
    alerte = alerte or timezone.now() - timedelta(hours=5)
    donnees = {
        "numero_systel": numero,
        "nature": "sap",
        "commune": "Matoury",
        "adresse": "",
        "alerte": alerte,
        "depart": alerte + timedelta(minutes=3),
        "arrivee": alerte + timedelta(minutes=12),
        "fin": alerte + timedelta(minutes=50),
        "retour": alerte + timedelta(minutes=70),
    } | champs
    return services.enregistrer_intervention(
        centre["cis"],
        donnees,
        engins=[centre["engin"]],
        personnel=[(centre["agent"], centre["engin"], "chef_agres", "Chef d'agrès")],
        par=centre["chef_garde"],
    )


def _rediger(rapport):
    rapport.situation = "Personne au sol"
    rapport.actions = "Bilan et transport"
    rapport.save()
    return rapport


# --- Enregistrement a posteriori ---------------------------------------------------------------


def test_enregistrer_cree_un_rapport_par_engin_et_une_trace_en_main_courante(centre):
    intervention = _intervention(centre)
    assert intervention.rapports.get().engin == centre["engin"]
    assert intervention.personnel.get().agent == centre["agent"]
    assert EvenementMainCourante.objects.get(intervention=intervention).categorie == "intervention"
    assert intervention.delai_arrivee == 12
    assert intervention.duree_totale == 70


def test_numero_systel_sans_doublon(centre):
    _intervention(centre)
    with pytest.raises(ValidationError):
        _intervention(centre)
    assert Intervention.objects.count() == 1


def test_horaires_dans_l_ordre(centre):
    alerte = timezone.now() - timedelta(hours=3)
    with pytest.raises(ValidationError):
        _intervention(centre, arrivee=alerte + timedelta(minutes=10), depart=alerte + timedelta(minutes=20))


def test_saisie_en_heures_passe_minuit(horloge):
    # En journée : le retour à 01:05 du lendemain d'hier n'est pas dans le futur.
    horloge(datetime.combine(timezone.localdate(), time(10, 0)))
    hier = timezone.localtime() - timedelta(days=1)
    formulaire = FormulaireIntervention(
        {
            "numero_systel": " 973-9 ",
            "nature": "sap",
            "commune": "Matoury",
            "alerte": hier.replace(hour=23, minute=40).strftime("%Y-%m-%dT%H:%M"),
            "depart": "23:43",
            "arrivee": "23:55",
            "fin": "00:30",
            "retour": "01:05",
        }
    )
    assert formulaire.is_valid(), formulaire.errors
    d = formulaire.donnees_intervention()
    assert d["numero_systel"] == "973-9"
    assert timezone.localtime(d["fin"]).date() == hier.date() + timedelta(days=1)
    assert d["retour"] - d["alerte"] == timedelta(minutes=85)


def test_une_alerte_future_est_refusee():
    demain = timezone.localtime() + timedelta(days=1)
    formulaire = FormulaireIntervention(
        {"numero_systel": "1", "nature": "sap", "commune": "X", "alerte": demain.strftime("%Y-%m-%dT%H:%M")}
    )
    assert not formulaire.is_valid()
    assert "alerte" in formulaire.errors


# --- Main courante et passation --------------------------------------------------------------


def test_main_courante_en_ajout_seul(centre):
    evt = services.ajouter_evenement(centre["cis"], "visite", "Visite du maire", centre["chef_garde"])
    evt.texte = "Autre chose"
    with pytest.raises(ValidationError):
        evt.save()
    rectif = services.ajouter_evenement(centre["cis"], "visite", "Visite du préfet", centre["chef_garde"], rectifie=evt)
    assert rectif.rectifie == evt


def test_passation_recue_par_la_garde_montante(centre, fabrique):
    centre["engin"].statut = "maintenance"
    centre["engin"].motif_indisponibilite = "Pneu"
    centre["engin"].save()
    passation = services.creer_passation(centre["cis"], centre["chef_garde"], points="RAS")
    assert passation.engins_hors_service[0]["indicatif"] == "VSX 1"
    with pytest.raises(ValidationError):
        services.accuser_reception(passation, centre["chef_garde"])
    montante = fabrique.utilisateur(Role.CHEF_GARDE, cis=centre["cis"])
    services.accuser_reception(passation, montante)
    assert passation.recue_par == montante


# --- Rapports ---------------------------------------------------------------------------------


def test_soumettre_exige_situation_et_actions(centre):
    rapport = _intervention(centre).rapports.get()
    with pytest.raises(ValidationError):
        services.soumettre(rapport, centre["chef_garde"])
    services.soumettre(_rediger(rapport), centre["chef_garde"])
    assert rapport.statut == Rapport.Statut.A_VALIDER
    assert Notification.objects.filter(destinataire=centre["chef_garde"], categorie="rapport").exists()


def test_valider_verrouille_et_decompte_le_stock_une_seule_fois(centre):
    rapport = _rediger(_intervention(centre).rapports.get())
    MaterielRapport.objects.create(
        rapport=rapport, nature="consomme", article=centre["compresses"], emplacement=centre["sac"], quantite=3
    )
    MaterielRapport.objects.create(rapport=rapport, nature="endommage", article=centre["collier"], quantite=1)
    services.soumettre(rapport, centre["chef_garde"])
    services.valider(rapport, centre["chef_garde"])
    rapport.refresh_from_db()
    assert rapport.statut == Rapport.Statut.VERROUILLE
    assert materiel.stock(centre["compresses"], centre["sac"]) == 17
    assert Anomalie.objects.filter(origine=Anomalie.Origine.RAPPORT).count() == 1
    rapport.observations = "modifié"
    with pytest.raises(ValidationError):
        rapport.save()

    # Correction : seule la différence repasse dans le stock, l'anomalie n'est pas dupliquée.
    v2 = services.corriger(rapport, centre["chef_garde"], "Quantité erronée")
    assert v2.version == 2 and v2.precedent == rapport
    v2.materiels.filter(nature="consomme").update(quantite=5)
    services.soumettre(v2, centre["chef_garde"])
    services.valider(v2, centre["chef_garde"])
    assert materiel.stock(centre["compresses"], centre["sac"]) == 15
    assert Anomalie.objects.filter(origine=Anomalie.Origine.RAPPORT).count() == 1
    rapport.refresh_from_db()
    assert rapport.statut == Rapport.Statut.REMPLACE


def test_corriger_exige_un_motif(centre):
    rapport = _rediger(_intervention(centre).rapports.get())
    services.soumettre(rapport, centre["chef_garde"])
    services.valider(rapport, centre["chef_garde"])
    with pytest.raises(ValidationError):
        services.corriger(rapport, centre["chef_garde"], " ")


def test_renvoyer_repasse_en_redaction(centre):
    rapport = _rediger(_intervention(centre).rapports.get())
    services.soumettre(rapport, centre["chef_garde"])
    services.renvoyer(rapport, centre["chef_garde"], "Préciser le devenir")
    assert rapport.statut == Rapport.Statut.BROUILLON


def test_victimes_sans_donnee_nominative_ni_medicale():
    noms = {f.name for f in Victime._meta.get_fields()}
    assert noms == {"id", "rapport", "nombre", "tranche_age", "sexe", "gravite", "devenir"}


def test_statistiques_ne_comptent_que_les_rapports_valides(centre):
    a = _intervention(centre, "A")
    _intervention(centre, "B")
    rapport = _rediger(a.rapports.get())
    services.soumettre(rapport, centre["chef_garde"])
    services.valider(rapport, centre["chef_garde"])
    jour = timezone.localdate()
    stats = services.statistiques(centre["cis"], jour - timedelta(days=1), jour)
    assert stats["total"] == 2 and stats["validees"] == 1
    assert stats["par_nature"]["sap"] == 1
    assert stats["agents"][0]["n"] == 1
    assert services.activite_agent(centre["agent"], jour - timedelta(days=1), jour)["interventions"] == 1


def test_relance_des_rapports_en_retard(centre, fabrique):
    redacteur = fabrique.utilisateur(Role.CHEF_AGRES, cis=centre["cis"])
    centre["agent"].utilisateur = redacteur
    centre["agent"].save()
    rapport = _intervention(centre, alerte=timezone.now() - timedelta(hours=30)).rapports.get()
    assert services.relancer_rapports() >= 1
    assert Notification.objects.filter(destinataire=redacteur, categorie="rapport").exists()
    rapport.refresh_from_db()
    assert rapport.relances == 1
    services.relancer_rapports()
    rapport.refresh_from_db()
    assert rapport.relances == 1  # la seconde relance attend le double du délai


# --- Vues --------------------------------------------------------------------------------------


def test_pages_du_chef_de_garde(client, centre):
    intervention = _intervention(centre)
    rapport = intervention.rapports.get()
    connecter(client, centre["chef_garde"])
    for url in [
        reverse("registre:registre"),
        reverse("registre:saisie"),
        reverse("registre:intervention", args=[intervention.pk]),
        reverse("registre:rapport", args=[rapport.pk]),
        reverse("registre:a_valider"),
        reverse("registre:main_courante"),
        reverse("registre:passation"),
        reverse("registre:statistiques"),
        f"{reverse('registre:engagement')}?alerte=2026-01-01T10:00",
    ]:
        assert client.get(url).status_code == 200, url


def test_saisie_par_formulaire(client, centre):
    connecter(client, centre["chef_garde"])
    alerte = timezone.localtime() - timedelta(hours=4)
    reponse = client.post(
        reverse("registre:saisie"),
        {
            "cis": centre["cis"].pk,
            "numero_systel": "973-55",
            "nature": "incendie",
            "commune": "Matoury",
            "alerte": alerte.strftime("%Y-%m-%dT%H:%M"),
            "retour": (alerte + timedelta(minutes=50)).strftime("%H:%M"),
            "engins": [centre["engin"].pk],
            "personnel": [centre["agent"].pk],
        },
    )
    assert reponse.status_code == 302
    intervention = Intervention.objects.get(numero_systel="973-55")
    assert intervention.personnel.get().agent == centre["agent"]
    assert intervention.rapports.count() == 1


def test_redaction_et_validation_par_les_vues(client, centre):
    rapport = _intervention(centre).rapports.get()
    connecter(client, centre["chef_garde"])
    url = reverse("registre:rapport", args=[rapport.pk])
    donnees = {
        "action": "soumettre",
        "situation": "Personne au sol",
        "actions": "Bilan",
        "moyens": "",
        "observations": "",
        "d_lieu": "Domicile",
        "victimes-TOTAL_FORMS": "1",
        "victimes-INITIAL_FORMS": "0",
        "victimes-0-nombre": "1",
        "victimes-0-tranche_age": "65+",
        "victimes-0-sexe": "f",
        "victimes-0-gravite": "legere",
        "victimes-0-devenir": "transport",
        "materiels-TOTAL_FORMS": "1",
        "materiels-INITIAL_FORMS": "0",
        "materiels-0-quantite": "1",
    }
    assert client.post(url, donnees).status_code == 302
    rapport.refresh_from_db()
    assert rapport.statut == Rapport.Statut.A_VALIDER
    assert rapport.details == {"lieu": "Domicile"}
    assert rapport.victimes.count() == 1
    client.post(reverse("registre:decision", args=[rapport.pk, "valider"]))
    rapport.refresh_from_db()
    assert rapport.statut == Rapport.Statut.VERROUILLE
    assert client.get(url).status_code == 200


def test_un_chef_d_agres_ne_valide_pas(client, centre, fabrique):
    rapport = _rediger(_intervention(centre).rapports.get())
    services.soumettre(rapport, centre["chef_garde"])
    connecter(client, fabrique.utilisateur(Role.CHEF_AGRES, cis=centre["cis"]))
    assert client.post(reverse("registre:decision", args=[rapport.pk, "valider"])).status_code == 403


def test_hors_perimetre_refuse(client, centre, org, fabrique):
    intervention = _intervention(centre)
    connecter(client, fabrique.utilisateur(Role.CHEF_GARDE, cis=org["b"]))
    assert client.get(reverse("registre:intervention", args=[intervention.pk])).status_code == 403
    assert client.get(reverse("registre:rapport", args=[intervention.rapports.get().pk])).status_code == 403


def test_l_agent_voit_ses_interventions(client, centre, fabrique):
    utilisateur = fabrique.utilisateur(Role.AGENT, cis=centre["cis"])
    centre["agent"].utilisateur = utilisateur
    centre["agent"].save()
    intervention = _intervention(centre)
    connecter(client, utilisateur)
    reponse = client.get(reverse("registre:registre"))
    assert reponse.status_code == 200
    assert intervention.numero_systel.encode() in reponse.content
    assert client.get(reverse("registre:main_courante")).status_code == 403
