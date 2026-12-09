"""Parc, stocks et anomalies (spec 7.3, 9, 21.6)."""

import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import connecter
from kazern.comptes.models import Role
from kazern.materiel import services
from kazern.materiel.models import (
    Anomalie,
    Article,
    DotationEngin,
    DotationType,
    Emplacement,
    Engin,
    HistoriqueDisponibilite,
    Mouvement,
    StatutEngin,
    TypeEngin,
)
from kazern.notifications.models import Notification

N = Mouvement.Nature


@pytest.fixture
def parc(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    engin = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1")
    compresses = Article.objects.create(sdis=org["sdis"], code="C", libelle="Compresses", perissable=True)
    gants = Article.objects.create(sdis=org["sdis"], code="G", libelle="Gants")
    reserve = Emplacement.objects.create(cis=cis, libelle="Réserve")
    sac = Emplacement.objects.create(cis=cis, engin=engin, libelle="Sac")
    referent = fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=cis)
    chef_garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis)
    return {
        "cis": cis,
        "type": type_engin,
        "engin": engin,
        "compresses": compresses,
        "gants": gants,
        "reserve": reserve,
        "sac": sac,
        "referent": referent,
        "chef_garde": chef_garde,
    }


def test_le_stock_est_la_somme_des_mouvements(parc):
    j = timezone.localdate()
    services.enregistrer_mouvement(
        nature=N.ENTREE,
        article=parc["compresses"],
        quantite=10,
        destination=parc["reserve"],
        peremption=j + timedelta(5),
    )
    services.enregistrer_mouvement(
        nature=N.ENTREE,
        article=parc["compresses"],
        quantite=8,
        destination=parc["reserve"],
        peremption=j + timedelta(90),
    )
    services.enregistrer_mouvement(
        nature=N.TRANSFERT, article=parc["compresses"], quantite=12, source=parc["reserve"], destination=parc["sac"]
    )
    assert services.stock(parc["compresses"], parc["reserve"]) == 6
    assert services.stock(parc["compresses"], parc["sac"]) == 12
    lots = services.stock_par_lot(emplacements=[parc["reserve"]])
    # Le lot qui périme en premier est pris en premier.
    assert lots[(parc["compresses"].pk, parc["reserve"].pk, j + timedelta(5))] == 0
    assert lots[(parc["compresses"].pk, parc["reserve"].pk, j + timedelta(90))] == 6
    assert not Anomalie.objects.exists()


def test_un_mouvement_rejoue_ne_compte_qu_une_fois(parc):
    uid = uuid.uuid4()
    for _ in range(3):
        services.enregistrer_mouvement(
            nature=N.ENTREE, article=parc["gants"], quantite=5, destination=parc["reserve"], uid=uid
        )
    assert services.stock(parc["gants"], parc["reserve"]) == 5


def test_sens_des_mouvements_controle(parc):
    with pytest.raises(ValidationError):
        services.enregistrer_mouvement(nature=N.ENTREE, article=parc["gants"], quantite=1, source=parc["reserve"])
    with pytest.raises(ValidationError):
        services.enregistrer_mouvement(
            nature=N.TRANSFERT, article=parc["gants"], quantite=1, source=parc["sac"], destination=parc["sac"]
        )


def test_stock_negatif_ouvre_une_anomalie(parc):
    services.enregistrer_mouvement(nature=N.ENTREE, article=parc["gants"], quantite=2, destination=parc["reserve"])
    services.enregistrer_mouvement(nature=N.CONSOMMATION, article=parc["gants"], quantite=5, source=parc["reserve"])
    assert services.stock(parc["gants"], parc["reserve"]) == -3
    anomalie = Anomalie.objects.get()
    assert anomalie.origine == Anomalie.Origine.STOCK
    assert Notification.objects.filter(destinataire=parc["referent"]).exists()


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    st.lists(
        st.tuples(st.sampled_from(["entree", "consommation", "transfert"]), st.integers(1, 9), st.booleans()),
        min_size=1,
        max_size=12,
    )
)
def test_propriete_stock_somme_et_jamais_negatif_sans_anomalie(parc, operations):
    """Spec 21.6 : stock = somme des mouvements ; aucun stock négatif sans anomalie."""
    Mouvement.objects.all().delete()
    Anomalie.objects.all().delete()
    attendu = {parc["reserve"].pk: 0, parc["sac"].pk: 0}
    for nature, quantite, vers_sac in operations:
        source, destination = (parc["sac"], parc["reserve"]) if vers_sac else (parc["reserve"], parc["sac"])
        if nature == "entree":
            services.enregistrer_mouvement(nature=nature, article=parc["gants"], quantite=quantite, destination=source)
            attendu[source.pk] += quantite
        elif nature == "consommation":
            services.enregistrer_mouvement(nature=nature, article=parc["gants"], quantite=quantite, source=source)
            attendu[source.pk] -= quantite
        else:
            services.enregistrer_mouvement(
                nature=nature, article=parc["gants"], quantite=quantite, source=source, destination=destination
            )
            attendu[source.pk] -= quantite
            attendu[destination.pk] += quantite
    for emplacement in (parc["reserve"], parc["sac"]):
        assert services.stock(parc["gants"], emplacement) == attendu[emplacement.pk]
    if min(attendu.values()) < 0:
        assert Anomalie.objects.filter(origine=Anomalie.Origine.STOCK).exists()


def test_alertes_peremption_par_palier_sans_doublon(parc):
    j = timezone.localdate()
    services.enregistrer_mouvement(
        nature=N.ENTREE,
        article=parc["compresses"],
        quantite=4,
        destination=parc["reserve"],
        peremption=j + timedelta(6),
    )
    services.enregistrer_mouvement(
        nature=N.ENTREE,
        article=parc["compresses"],
        quantite=4,
        destination=parc["reserve"],
        peremption=j + timedelta(200),
    )
    assert services.alerter_peremptions(j) == 1
    assert services.alerter_peremptions(j) == 0
    # Le même lot repasse un palier : nouvelle alerte (périmé).
    assert services.alerter_peremptions(j + timedelta(7)) == 1
    lot = services.lots_a_surveiller([parc["reserve"]], j)[0]
    assert lot["palier"] == 7


def test_dotation_surchargee_par_engin(parc):
    DotationType.objects.create(type_engin=parc["type"], article=parc["gants"], quantite=2, emplacement="Cellule")
    DotationType.objects.create(type_engin=parc["type"], article=parc["compresses"], quantite=20, emplacement="Sac")
    DotationEngin.objects.create(engin=parc["engin"], article=parc["gants"], quantite=3, emplacement="Cellule")
    DotationEngin.objects.create(engin=parc["engin"], article=parc["compresses"], quantite=0, emplacement="Sac")
    lignes = services.dotation(parc["engin"])
    assert [(ligne.article, ligne.quantite, ligne.specifique) for ligne in lignes] == [(parc["gants"], 3, True)]


def test_disponibilite_historisee(parc):
    with pytest.raises(ValidationError):
        services.changer_disponibilite(parc["engin"], StatutEngin.INDISPONIBLE)
    services.changer_disponibilite(parc["engin"], StatutEngin.INDISPONIBLE, motif="Pompe HS", par=parc["chef_garde"])
    services.changer_disponibilite(parc["engin"], StatutEngin.EN_SERVICE, par=parc["chef_garde"])
    historique = list(HistoriqueDisponibilite.objects.order_by("debut"))
    assert [h.statut for h in historique] == ["indisponible", "en_service"]
    assert historique[0].fin is not None and historique[1].fin is None
    parc["engin"].refresh_from_db()
    assert parc["engin"].disponible and parc["engin"].motif_indisponibilite == ""


def test_cycle_de_vie_d_une_anomalie(parc):
    a = services.creer_anomalie(parc["cis"], "Feu HS", engin=parc["engin"])
    with pytest.raises(ValidationError):
        services.changer_statut(a, Anomalie.Statut.CLOTUREE)
    with pytest.raises(ValidationError):
        services.changer_statut(a, Anomalie.Statut.TRANSMISE)  # sans destinataire
    services.changer_statut(a, Anomalie.Statut.TRANSMISE, destinataire="Atelier")
    services.changer_statut(a, Anomalie.Statut.EN_COURS)
    services.changer_statut(a, Anomalie.Statut.RESOLUE)
    with pytest.raises(ValidationError):
        services.changer_statut(a, Anomalie.Statut.OUVERTE)  # contrôle négatif sans explication
    services.changer_statut(a, Anomalie.Statut.OUVERTE, commentaire="Toujours HS")
    services.changer_statut(a, Anomalie.Statut.RESOLUE)
    with pytest.raises(ValidationError):
        services.changer_statut(a, Anomalie.Statut.CLOTUREE)
    a = services.changer_statut(a, Anomalie.Statut.CLOTUREE, commentaire="Ampoule changée, contrôlé")
    assert a.statut == "cloturee" and a.suivi.count() == 6


def test_anomalie_meme_reference_une_seule_fois(parc):
    a = services.creer_anomalie(parc["cis"], "X", origine=Anomalie.Origine.VERIFICATION, reference="f:1")
    b = services.creer_anomalie(parc["cis"], "X", origine=Anomalie.Origine.VERIFICATION, reference="f:1")
    assert a.pk == b.pk


def test_vues_et_perimetre(client, parc, fabrique, org):
    agent_u = fabrique.utilisateur(Role.AGENT, cis=parc["cis"])
    connecter(client, agent_u)
    for nom in (
        "materiel:parc",
        "materiel:stocks",
        "materiel:peremptions",
        "materiel:serialises",
        "materiel:anomalies",
    ):
        assert client.get(reverse(nom)).status_code == 200, nom
    assert client.get(reverse("materiel:engin", args=[parc["engin"].pk])).status_code == 200
    # Un agent ne décide pas de la disponibilité.
    reponse = client.post(reverse("materiel:disponibilite", args=[parc["engin"].pk]), {"statut": "en_service"})
    assert reponse.status_code == 403
    # Engin d'un autre centre : refusé.
    autre_type = TypeEngin.objects.create(sdis=org["sdis"], code="ZZ", libelle="Autre")
    autre = Engin.objects.create(cis=org["b"], type=autre_type, indicatif="ZZ 1")
    assert client.get(reverse("materiel:engin", args=[autre.pk])).status_code == 403
    # Signaler une anomalie : ouvert à l'agent.
    reponse = client.post(
        reverse("materiel:nouvelle_anomalie"),
        {"titre": "Rétroviseur cassé", "engin": parc["engin"].pk, "priorite": "normale"},
    )
    assert reponse.status_code == 302 and Anomalie.objects.filter(titre="Rétroviseur cassé").exists()


def test_chef_de_garde_change_la_disponibilite(client, parc):
    connecter(client, parc["chef_garde"])
    reponse = client.post(
        reverse("materiel:disponibilite", args=[parc["engin"].pk]), {"statut": "indisponible", "motif": "Crevaison"}
    )
    assert reponse.status_code == 302
    parc["engin"].refresh_from_db()
    assert parc["engin"].statut == "indisponible"


def test_mouvement_par_formulaire(client, parc):
    connecter(client, parc["referent"])
    url = reverse("materiel:mouvement")
    assert client.get(url).status_code == 200
    donnees = {
        "uid": str(uuid.uuid4()),
        "nature": "entree",
        "article": parc["gants"].pk,
        "quantite": 4,
        "destination": parc["reserve"].pk,
    }
    assert client.post(url, donnees).status_code == 302
    assert client.post(url, donnees).status_code == 302  # double envoi : rien de plus
    assert services.stock(parc["gants"], parc["reserve"]) == 4
