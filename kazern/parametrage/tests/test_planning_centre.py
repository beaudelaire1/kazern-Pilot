"""Paramétrage P5 : types d'engins, POJ, groupes de garde, désignation des chefs, qui est qui."""

from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Habilitation, Role
from kazern.core.temps import fuseau
from kazern.materiel.models import Engin, TypeEngin
from kazern.planning import selectors
from kazern.planning.models import AffectationGarde, Creneau, Equipe, ModeleCreneau, ObjectifPOJ, Planning

pytestmark = pytest.mark.django_db


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="FPX", libelle="Fourgon test")
    fpt = Engin.objects.create(cis=cis, type=type_engin, indicatif="FPX 1", ordre=1)
    vsav = Engin.objects.create(cis=cis, type=type_engin, indicatif="VSX 1", ordre=2)
    jour = ModeleCreneau.objects.create(cis=cis, libelle="Jour", code="J", heure_debut="07:30", duree_heures=12)
    nuit = ModeleCreneau.objects.create(
        cis=cis, libelle="Nuit", code="N", heure_debut="19:30", duree_heures=12, nuit=True
    )
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    agents = [fabrique.agent(cis) for _ in range(4)]
    return {
        "cis": cis,
        "type": type_engin,
        "fpt": fpt,
        "vsav": vsav,
        "jour": jour,
        "nuit": nuit,
        "chef": chef,
        "agents": agents,
        **org,
    }


def _url(nom, *args, cis=None):
    return reverse(f"parametrage:{nom}", args=args) + (f"?cis={cis.pk}" if cis else "")


# --- P5.1 Types d'engins --------------------------------------------------------------------------


def test_types_engins_crud_complet(client, org, fabrique):
    referent = fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=org["a"])
    connecter(client, referent)
    assert (
        client.post(_url("nouveau", "types-engins"), {"code": "CCX", "libelle": "Camion feux de forêt"}).status_code
        == 302
    )
    t = TypeEngin.objects.get(code="CCX")
    assert t.sdis == org["sdis"]
    client.post(_url("edition", "types-engins", t.pk), {"code": "CCX", "libelle": "CCX moyen"})
    t.refresh_from_db()
    assert t.libelle == "CCX moyen"
    liste = client.get(_url("liste", "types-engins")).content.decode()
    assert "CCX moyen" in liste
    page = client.get(_url("edition", "types-engins", t.pk)).content.decode()
    assert reverse("materiel:arborescence", args=["type", t.pk]) in page
    client.post(_url("archiver", "types-engins", t.pk))
    t.refresh_from_db()
    assert not t.actif
    client.post(_url("archiver", "types-engins", t.pk))  # restaurer
    t.refresh_from_db()
    assert t.actif
    # Sans engin ni poste rattaché, il se supprime pour de bon.
    assert client.post(_url("supprimer", "types-engins", t.pk)).status_code == 302
    assert not TypeEngin.objects.filter(pk=t.pk).exists()
    assert EvenementAudit.objects.filter(acteur=referent).count() >= 4


def test_type_avec_engins_ne_se_supprime_pas(client, centre, fabrique):
    connecter(client, fabrique.utilisateur(Role.ADMINISTRATEUR, sdis=centre["sdis"]))
    client.post(_url("supprimer", "types-engins", centre["type"].pk))
    assert TypeEngin.objects.filter(pk=centre["type"].pk).exists()


# --- P5.2 POJ -------------------------------------------------------------------------------------


def test_poj_saisie_et_controles(client, centre):
    connecter(client, centre["chef"])
    url = _url("nouveau", "poj", cis=centre["cis"])
    assert (
        client.post(
            url, {"engin": centre["fpt"].pk, "modele": centre["jour"].pk, "effectif_min": 6, "jours": "1111111"}
        ).status_code
        == 302
    )
    assert client.post(url, {"engin": centre["fpt"].pk, "effectif_min": 4, "jours": "1111100"}).status_code == 302
    assert ObjectifPOJ.objects.filter(cis=centre["cis"]).count() == 2
    # Doublon pour le même engin et le même créneau : refusé.
    doublon = client.post(
        url, {"engin": centre["fpt"].pk, "modele": centre["jour"].pk, "effectif_min": 3, "jours": "1111111"}
    )
    assert doublon.status_code == 200 and ObjectifPOJ.objects.count() == 2
    # Jours mal saisis, effectif nul : refusés avec un message sur le champ.
    mauvais = client.post(url, {"engin": centre["vsav"].pk, "effectif_min": 3, "jours": "12"})
    assert mauvais.status_code == 200 and "7 chiffres" in mauvais.content.decode()
    nul = client.post(url, {"engin": centre["vsav"].pk, "effectif_min": 0, "jours": "1111111"})
    assert nul.status_code == 200 and ObjectifPOJ.objects.count() == 2


def test_poj_engin_d_un_autre_centre_refuse(client, centre):
    autre = Engin.objects.create(cis=centre["b"], type=centre["type"], indicatif="FPX B")
    connecter(client, centre["chef"])
    reponse = client.post(
        _url("nouveau", "poj", cis=centre["cis"]), {"engin": autre.pk, "effectif_min": 4, "jours": "1111111"}
    )
    assert reponse.status_code == 200 and not ObjectifPOJ.objects.exists()


def test_couverture_poj(centre, django_assert_max_num_queries):
    mois = timezone.localdate().replace(day=1)
    planning = Planning.objects.create(cis=centre["cis"], mois=mois)
    lundi = mois + timedelta(days=(7 - mois.weekday()) % 7)
    tz = fuseau()

    def creneau(modele, jour, heure):
        debut = datetime.combine(jour, heure, tzinfo=tz)
        return Creneau.objects.create(planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=12))

    from datetime import time

    c_jour = creneau(centre["jour"], lundi, time(7, 30))
    c_nuit = creneau(centre["nuit"], lundi, time(19, 30))
    c_dimanche = creneau(centre["jour"], lundi + timedelta(days=6), time(7, 30))
    ObjectifPOJ.objects.create(cis=centre["cis"], engin=centre["fpt"], modele=centre["jour"], effectif_min=3)
    ObjectifPOJ.objects.create(cis=centre["cis"], engin=centre["fpt"], effectif_min=2, jours="1111100")
    for agent in centre["agents"][:2]:
        AffectationGarde.objects.create(
            creneau=c_jour, agent=agent, engin=centre["fpt"], debut=c_jour.debut, fin=c_jour.fin, regime="garde_postee"
        )
    with django_assert_max_num_queries(3):
        lignes = selectors.couverture_poj(centre["cis"].pk, [c_jour, c_nuit, c_dimanche])
    resume = [(x.creneau.pk, x.engin.indicatif, x.attendu, x.affectes, x.manque) for x in lignes]
    assert resume == [
        (c_jour.pk, "FPX 1", 3, 2, 1),  # l'objectif du créneau jour l'emporte
        (c_nuit.pk, "FPX 1", 2, 0, 2),  # sinon l'objectif « tous créneaux »
        (c_dimanche.pk, "FPX 1", 3, 0, 3),  # l'objectif jour vaut 7 jours sur 7
    ]


# --- P5.3 Groupes de garde et désignations --------------------------------------------------------


def test_groupe_de_garde_avec_chef_et_membres(client, centre, fabrique):
    a = centre["agents"]
    connecter(client, centre["chef"])
    reponse = client.post(
        _url("nouveau", "groupes-garde", cis=centre["cis"]),
        {"nom": "A", "chef": a[0].pk, "adjoint": a[1].pk, "membres": [a[0].pk, a[1].pk, a[2].pk]},
    )
    assert reponse.status_code == 302
    g = Equipe.objects.get(cis=centre["cis"], nom="A")
    assert g.chef == a[0] and g.adjoint == a[1] and g.membres.count() == 3
    # Un agent d'un autre centre ne peut pas y être placé.
    etranger = fabrique.agent(centre["b"])
    refus = client.post(_url("edition", "groupes-garde", g.pk, cis=centre["cis"]), {"nom": "A", "chef": etranger.pk})
    assert refus.status_code == 200
    g.refresh_from_db()
    assert g.chef == a[0]


def test_designer_un_chef_de_garde(client, centre, fabrique):
    agent = centre["agents"][0]
    agent.utilisateur = fabrique.utilisateur(Role.AGENT, cis=centre["cis"])
    agent.save()
    connecter(client, centre["chef"])
    url = _url("nouveau", "chefs", cis=centre["cis"])
    debut = timezone.localdate().isoformat()
    assert (
        client.post(url, {"utilisateur": agent.utilisateur.pk, "role": Role.CHEF_GARDE, "debut": debut}).status_code
        == 302
    )
    h = Habilitation.objects.get(utilisateur=agent.utilisateur, role=Role.CHEF_GARDE)
    assert h.cis == centre["cis"] and h.sdis is None
    # Un rôle plus élevé ne se donne pas depuis cet écran.
    client.post(url, {"utilisateur": agent.utilisateur.pk, "role": Role.CHEF_CENTRE, "debut": debut})
    assert not Habilitation.objects.filter(utilisateur=agent.utilisateur, role=Role.CHEF_CENTRE).exists()
    # La liste ne montre que les chefs de ce centre.
    liste = client.get(_url("liste", "chefs", cis=centre["cis"])).content.decode()
    assert agent.utilisateur.username in liste or agent.utilisateur.get_full_name() in liste


@pytest.mark.parametrize("role", [Role.CHEF_GARDE, Role.REFERENT_MATERIEL, Role.AGENT])
def test_designations_reservees_au_chef_de_centre(client, centre, fabrique, role):
    connecter(client, fabrique.utilisateur(role, cis=centre["cis"]))
    for cle in ("poj", "groupes-garde", "chefs", "creneaux-types"):
        assert client.get(_url("liste", cle, cis=centre["cis"])).status_code == 403


# --- P5.4 Qui est qui -----------------------------------------------------------------------------


def test_qui_est_qui(client, centre, fabrique):
    a = centre["agents"]
    chef_garde = fabrique.utilisateur(
        Role.CHEF_GARDE, cis=centre["cis"], first_name="Jean", last_name="Garde", email="jg@sdis.test"
    )
    a[0].utilisateur, a[0].telephone = chef_garde, "0694 00 00 01"
    a[0].save()
    ancien = fabrique.utilisateur(Role.CHEF_AGRES, cis=centre["cis"], last_name="Parti")
    Habilitation.objects.filter(utilisateur=ancien).update(fin=timezone.localdate() - timedelta(days=1))
    Equipe.objects.create(cis=centre["cis"], nom="Bleue", chef=a[0])
    simple = fabrique.utilisateur(Role.AGENT, cis=centre["cis"])
    a[1].utilisateur = simple
    a[1].save()
    connecter(client, simple)
    page = client.get(reverse("personnel:qui_est_qui"))
    html = page.content.decode()
    assert page.status_code == 200
    assert "Chefs de garde" in html and a[0].nom.upper() in html and "jg@sdis.test" in html
    assert "0694 00 00 01" not in html  # téléphone personnel réservé
    assert "Parti" not in html  # désignation terminée
    assert "Bleue" in html
    connecter(client, centre["chef"])
    assert "0694 00 00 01" in client.get(reverse("personnel:qui_est_qui")).content.decode()


def test_qui_est_qui_hors_centre(client, centre, fabrique):
    connecter(client, fabrique.utilisateur(Role.AGENT, cis=centre["b"]))
    page = client.get(reverse("personnel:qui_est_qui") + f"?cis={centre['cis'].pk}")
    assert page.status_code == 200 and page.context["cis"] == centre["b"]  # on reste dans son propre centre
