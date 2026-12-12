"""Calendrier annuel des formations (P9.2) : modalités, séances, liste d'attente, émargement, indisponibilité."""

from datetime import date, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.competences.eligibilite import Exigence, evaluer
from kazern.competences.models import Competence
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.comptes.models import Role
from kazern.notifications.models import Notification
from kazern.rh import formations
from kazern.rh.models import Emargement, Inscription, SessionFormation

LUNDI = date(2027, 3, 1)  # un lundi
TZ = timezone.get_current_timezone()


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    referent = fabrique.utilisateur(Role.REFERENT_FORMATION, cis=cis)
    agents = [fabrique.agent(cis, utilisateur=fabrique.utilisateur(Role.AGENT, cis=cis)) for _ in range(4)]
    competence = Competence.objects.create(
        sdis=org["sdis"], code="FI", libelle="Équipier", categorie="emploi", duree_validite_mois=36
    )
    return {"cis": cis, "chef": chef, "referent": referent, "agents": agents, "competence": competence, **org}


def _session(centre, modalite, d0, d1, h0=time(8), h1=time(17), jours="1111100", **champs):
    return SessionFormation(
        cis=centre["cis"],
        nature="initiale",
        competence=centre["competence"],
        intitule=f"Session {modalite}",
        modalite=modalite,
        jours=jours,
        debut=datetime.combine(d0, h0, tzinfo=TZ),
        fin=datetime.combine(d1, h1, tzinfo=TZ),
        **champs,
    )


@pytest.mark.parametrize(
    ("modalite", "jours", "h0", "h1", "attendu"),
    [
        (
            "bloc",
            "1111100",
            time(8),
            time(17),
            ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "13", "14"],
        ),
        ("week_ends", "1111100", time(8), time(17), ["06", "07", "13", "14"]),
        ("soirees", "0101000", time(18, 30), time(21, 30), ["02", "04", "09", "11"]),
    ],
)
def test_seances_selon_la_modalite(centre, modalite, jours, h0, h1, attendu):
    session = _session(centre, modalite, LUNDI, LUNDI + timedelta(days=13), h0, h1, jours)
    seances = formations.calculer_seances(session)
    assert [f"{d.day:02d}" for d, _ in seances] == attendu
    assert all((timezone.localtime(d).time(), timezone.localtime(f).time()) == (h0, h1) for d, f in seances)


def test_seance_unique_et_erreurs(centre):
    unique = _session(centre, "unique", LUNDI, LUNDI + timedelta(days=1), time(20), time(6))
    assert len(formations.calculer_seances(unique)) == 1  # une nuit : séance unique à cheval sur deux jours
    with pytest.raises(ValidationError, match="heure de fin"):
        formations.calculer_seances(_session(centre, "bloc", LUNDI, LUNDI + timedelta(days=2), time(20), time(6)))
    with pytest.raises(ValidationError, match="Aucune séance"):
        formations.calculer_seances(_session(centre, "week_ends", LUNDI, LUNDI + timedelta(days=3)))
    with pytest.raises(ValidationError):
        formations.calculer_seances(_session(centre, "soirees", LUNDI, LUNDI + timedelta(days=3), jours="0000000"))
    with pytest.raises(ValidationError, match="Plus de"):
        formations.calculer_seances(_session(centre, "bloc", LUNDI, LUNDI + timedelta(days=200)))


def test_enregistrement_cree_puis_recale_les_seances(centre):
    session = formations.enregistrer_session(
        _session(centre, "week_ends", LUNDI, LUNDI + timedelta(days=13)), centre["referent"]
    )
    assert session.seances.count() == 4
    session.modalite = "bloc"
    formations.enregistrer_session(session, centre["referent"])
    assert session.seances.count() == 14


def test_liste_d_attente_promotion_et_convocations(centre):
    a = centre["agents"]
    session = formations.enregistrer_session(
        _session(centre, "bloc", LUNDI, LUNDI + timedelta(days=2), places=2), centre["referent"]
    )
    assert formations.inscrire(session, a[:4], centre["referent"]) == {"inscrits": 2, "attente": 2}
    assert Notification.objects.filter(titre="Convocation en formation").count() == 2
    assert Notification.objects.filter(titre="Formation : liste d'attente").count() == 2
    formations.desinscrire(session, a[0], centre["referent"])
    assert Inscription.objects.get(session=session, agent=a[2]).presence == "inscrit"  # premier de la liste
    assert Inscription.objects.get(session=session, agent=a[3]).presence == "attente"
    assert Notification.objects.filter(destinataire=a[2].utilisateur, titre="Convocation en formation").exists()
    formations.desinscrire(session, a[3], centre["referent"])  # retirer un attendant ne promeut personne
    assert session.inscriptions.filter(presence="inscrit").count() == 2


def test_emargement_et_cloture(centre):
    a = centre["agents"]
    debut = timezone.localdate() - timedelta(days=3)
    session = formations.enregistrer_session(
        _session(centre, "bloc", debut, debut + timedelta(days=1)), centre["referent"]
    )
    formations.inscrire(session, a[:3], centre["referent"])
    j1, j2 = session.seances.all()
    assert formations.presents_proposes(session) == {x.id for x in a[:3]}
    formations.emarger(j1, {a[0].id, a[1].id}, centre["referent"])
    formations.emarger(j2, {a[0].id, a[1].id, a[2].id}, centre["referent"])
    assert formations.presents_proposes(session) == {a[0].id, a[1].id}
    formations.emarger(j1, {a[0].id}, centre["referent"])  # correction : a1 absent le premier jour
    assert Emargement.objects.filter(seance=j1, present=False).count() == 2
    session.modalite = "unique"
    with pytest.raises(ValidationError, match="présences"):
        formations.enregistrer_session(session, centre["referent"])
    session.refresh_from_db()
    formations.cloturer(session, formations.presents_proposes(session), centre["referent"])
    with pytest.raises(ValidationError, match="close"):
        formations.emarger(j1, set(), centre["referent"])


def test_emargement_pas_avant_la_seance(centre):
    session = formations.enregistrer_session(
        _session(centre, "unique", LUNDI, LUNDI, time(8), time(12)), centre["referent"]
    )
    with pytest.raises(ValidationError, match="pas encore commencé"):
        formations.emarger(session.seances.get(), set(), centre["referent"])


def test_seance_rend_indisponible_au_planning(centre):
    a = centre["agents"]
    session = formations.enregistrer_session(
        _session(centre, "soirees", LUNDI, LUNDI + timedelta(days=6), time(18, 30), time(21, 30), "0100000"),
        centre["referent"],
    )
    formations.inscrire(session, [a[0]], centre["referent"])
    mardi_soir = datetime.combine(LUNDI + timedelta(days=1), time(19), tzinfo=TZ)
    ctx = charger_contextes([a[0].id, a[1].id], mardi_soir, mardi_soir + timedelta(hours=12))
    regles = charger_regles(centre["sdis"].pk)
    motifs = evaluer(ctx[a[0].id], Exigence("garde"), mardi_soir, mardi_soir + timedelta(hours=12), regles).motifs
    assert any("formation (Session soirees)" in m for m in motifs)
    assert not any(
        "formation" in m
        for m in evaluer(ctx[a[1].id], Exigence("garde"), mardi_soir, mardi_soir + timedelta(hours=12), regles).motifs
    )


def test_calendrier_annuel(client, centre, django_assert_max_num_queries):
    session = formations.enregistrer_session(
        _session(centre, "week_ends", LUNDI, LUNDI + timedelta(days=13)), centre["referent"]
    )
    formations.inscrire(session, [centre["agents"][0]], centre["referent"])
    mois = formations.calendrier_annuel(centre["cis"], 2027)
    assert len(mois) == 12 and mois[2].sessions == [session]
    jours = [j for s in mois[2].semaines for j in s if j.seances]
    assert [j.jour.day for j in jours] == [6, 7, 13, 14]
    # Un agent du centre consulte, sans les liens de gestion ; ses formations sont marquées.
    connecter(client, centre["agents"][0].utilisateur)
    with django_assert_max_num_queries(25):
        page = client.get(reverse("rh:calendrier_formations") + "?annee=2027").content.decode()
    assert "Session week_ends" in page and "jour-formation--moi" in page and "Nouvelle session" not in page
    connecter(client, centre["referent"])
    page = client.get(reverse("rh:calendrier_formations") + "?annee=2027").content.decode()
    assert "Nouvelle session" in page and reverse("rh:session", args=[session.uid]) in page


def test_ecran_emargement(client, centre):
    a = centre["agents"]
    debut = timezone.localdate() - timedelta(days=1)
    session = formations.enregistrer_session(_session(centre, "unique", debut, debut), centre["referent"])
    formations.inscrire(session, a[:2], centre["referent"])
    seance = session.seances.get()
    connecter(client, centre["referent"])
    page = client.get(reverse("rh:session", args=[session.uid])).content.decode()
    assert "À émarger" in page and reverse("rh:emargement", args=[session.uid, seance.pk]) in page
    reponse = client.post(
        reverse("rh:action_session", args=[session.uid, "emarger"]), {"seance": seance.pk, "presents": [a[0].pk]}
    )
    assert reponse.status_code == 302
    assert dict(Emargement.objects.values_list("inscription__agent_id", "present")) == {a[0].pk: True, a[1].pk: False}
    connecter(client, a[0].utilisateur)
    assert client.get(reverse("rh:emargement", args=[session.uid, seance.pk])).status_code == 403
