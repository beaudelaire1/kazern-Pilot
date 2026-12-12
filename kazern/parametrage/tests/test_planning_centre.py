"""Paramétrage P5 : types d'engins, POJ, groupes de garde, désignation des chefs, qui est qui."""

from datetime import date, datetime, timedelta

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
    t = centre["type"].pk
    assert (
        client.post(
            url, {"type_engin": t, "modele": centre["jour"].pk, "effectif_min": 6, "jours": "1111111"}
        ).status_code
        == 302
    )
    assert (
        client.post(url, {"type_engin": t, "effectif_min": 4, "engins_a_armer": 1, "jours": "1111100"}).status_code
        == 302
    )
    assert ObjectifPOJ.objects.filter(cis=centre["cis"]).count() == 2
    tous = ObjectifPOJ.objects.get(modele=None)
    assert (tous.type_engin, tous.engins_a_armer) == (centre["type"], 1)
    # Deux objectifs du même type et créneau ne se chevauchent pas (jours × saison) : doublons refusés.
    doublon = client.post(url, {"type_engin": t, "modele": centre["jour"].pk, "effectif_min": 3, "jours": "1111111"})
    assert doublon.status_code == 200 and "chevauche" in doublon.content.decode()
    doublon_tous = client.post(url, {"type_engin": t, "effectif_min": 3, "jours": "1111111"})
    assert doublon_tous.status_code == 200 and ObjectifPOJ.objects.count() == 2
    # Jours mal saisis, effectif nul, zéro engin à armer : refusés avec un message sur le champ.
    mauvais = client.post(url, {"type_engin": t, "modele": centre["nuit"].pk, "effectif_min": 3, "jours": "12"})
    assert mauvais.status_code == 200 and "7 chiffres" in mauvais.content.decode()
    nul = client.post(url, {"type_engin": t, "modele": centre["nuit"].pk, "effectif_min": 0, "jours": "1111111"})
    assert nul.status_code == 200 and ObjectifPOJ.objects.count() == 2
    zero = client.post(
        url,
        {"type_engin": t, "modele": centre["nuit"].pk, "effectif_min": 2, "engins_a_armer": 0, "jours": "1111111"},
    )
    assert zero.status_code == 200 and ObjectifPOJ.objects.count() == 2
    # La liste montre le type, l'effectif par engin et le nombre d'engins à armer.
    liste = client.get(_url("liste", "poj", cis=centre["cis"])).content.decode()
    assert "FPX — Fourgon test" in liste and "Tous" in liste


def test_poj_type_absent_du_centre_refuse(client, centre):
    """Seuls les types dont le centre possède un engin (non réformé) sont proposés."""
    ailleurs = TypeEngin.objects.create(sdis=centre["sdis"], code="BEA", libelle="Bateau")
    Engin.objects.create(cis=centre["b"], type=ailleurs, indicatif="BEA B")
    reforme = TypeEngin.objects.create(sdis=centre["sdis"], code="OLD", libelle="Ancien")
    Engin.objects.create(cis=centre["cis"], type=reforme, indicatif="OLD 1", statut="reforme")
    connecter(client, centre["chef"])
    url = _url("nouveau", "poj", cis=centre["cis"])
    for type_engin in (ailleurs, reforme):
        reponse = client.post(url, {"type_engin": type_engin.pk, "effectif_min": 4, "jours": "1111111"})
        assert reponse.status_code == 200
    assert not ObjectifPOJ.objects.exists()


def test_couverture_poj_par_type(centre, django_assert_max_num_queries):
    """Deux engins du même type : chacun doit atteindre l'effectif, un engin trop armé ne compense pas."""
    from datetime import time

    mois = timezone.localdate().replace(day=1)
    planning = Planning.objects.create(cis=centre["cis"], mois=mois)
    lundi = mois + timedelta(days=(7 - mois.weekday()) % 7)
    tz = fuseau()

    def creneau(modele, jour, heure):
        debut = datetime.combine(jour, heure, tzinfo=tz)
        return Creneau.objects.create(planning=planning, modele=modele, debut=debut, fin=debut + timedelta(hours=12))

    def affecter(c, engin, agents):
        for agent in agents:
            AffectationGarde.objects.create(
                creneau=c, agent=agent, engin=engin, debut=c.debut, fin=c.fin, regime="garde_postee"
            )

    c_jour = creneau(centre["jour"], lundi, time(7, 30))
    c_nuit = creneau(centre["nuit"], lundi, time(19, 30))
    c_dimanche = creneau(centre["jour"], lundi + timedelta(days=6), time(7, 30))
    c_samedi_nuit = creneau(centre["nuit"], lundi + timedelta(days=5), time(19, 30))
    # Jour : 3 par engin sur les 2 engins du type ; tous créneaux : 2 sur 1 engin, du lundi au vendredi.
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["type"], modele=centre["jour"], effectif_min=3)
    ObjectifPOJ.objects.create(
        cis=centre["cis"], type_engin=centre["type"], effectif_min=2, engins_a_armer=1, jours="1111100"
    )
    affecter(c_jour, centre["fpt"], centre["agents"])  # 4 sur le premier engin, 0 sur le second
    affecter(c_nuit, centre["vsav"], centre["agents"][:1])  # 1 sur le second engin
    with django_assert_max_num_queries(3):
        lignes = selectors.couverture_poj(centre["cis"].pk, [c_jour, c_nuit, c_dimanche, c_samedi_nuit])
    resume = [(x.creneau.pk, x.type_engin.code, x.attendu, x.affectes, x.manque) for x in lignes]
    assert resume == [
        (c_jour.pk, "FPX", 6, 3, 3),  # 4 agents plafonnés à 3 ; le second engin vide manque de 3
        (c_nuit.pk, "FPX", 2, 1, 1),  # un engin à armer : le mieux armé est retenu
        (c_dimanche.pk, "FPX", 6, 0, 6),  # l'objectif du créneau jour vaut 7 jours sur 7
    ]  # samedi nuit : l'objectif « tous créneaux » ne concerne pas le week-end
    assert [(e.indicatif, n) for e, n in lignes[1].engins] == [("VSX 1", 1)]
    assert lignes[0].libelle_manque == "3 manquants" and not lignes[0].tenu


def test_couverture_poj_engins_absents_du_centre(centre):
    """Trois engins à armer pour deux engins du type au centre : l'engin absent compte pour tout son effectif."""
    from datetime import time

    mois = timezone.localdate().replace(day=1)
    planning = Planning.objects.create(cis=centre["cis"], mois=mois)
    debut = datetime.combine(mois, time(7, 30), tzinfo=fuseau())
    c = Creneau.objects.create(planning=planning, modele=centre["jour"], debut=debut, fin=debut + timedelta(hours=12))
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["type"], effectif_min=2, engins_a_armer=3)
    (ligne,) = selectors.couverture_poj(centre["cis"].pk, [c])
    assert (ligne.attendu, ligne.manque, ligne.engins_manquants, len(ligne.engins)) == (6, 6, 1, 2)


def test_poj_affiche_sur_le_creneau(client, centre):
    from datetime import time

    mois = timezone.localdate().replace(day=1)
    planning = Planning.objects.create(cis=centre["cis"], mois=mois)
    debut = datetime.combine(mois, time(7, 30), tzinfo=fuseau())
    c = Creneau.objects.create(planning=planning, modele=centre["jour"], debut=debut, fin=debut + timedelta(hours=12))
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["type"], effectif_min=2)
    connecter(client, centre["chef"])
    html = client.get(reverse("planning:creneau", args=[c.pk])).content.decode()
    assert "POJ du créneau" in html and "FPX — 0/4" in html and "4 manquants" in html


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
    # T14 / T88 : un centre explicite hors périmètre est refusé, sans repli silencieux.
    assert client.get(reverse("personnel:qui_est_qui") + f"?cis={centre['cis'].pk}").status_code == 403
    page = client.get(reverse("personnel:qui_est_qui"))
    assert page.status_code == 200 and page.context["cis"] == centre["b"]  # sans paramètre : son propre centre


def test_poj_saison_seche(client, centre):
    """Un objectif de saison complète l'objectif hors saison du même type ; il s'applique selon le mois."""
    from datetime import time

    connecter(client, centre["chef"])
    url = _url("nouveau", "poj", cis=centre["cis"])
    t = centre["type"].pk
    hors = {"type_engin": t, "effectif_min": 2, "jours": "1111111", "mois": "111111100001"}
    seche = {"type_engin": t, "effectif_min": 4, "jours": "1111111", "mois": "000000011110"}
    assert client.post(url, hors).status_code == 302
    assert client.post(url, seche).status_code == 302
    chevauche = client.post(url, {**seche, "mois": "000000000011"})
    assert chevauche.status_code == 200 and "chevauche" in chevauche.content.decode()
    mal = client.post(url, {**seche, "mois": "0101"})
    assert mal.status_code == 200 and "12 chiffres" in mal.content.decode()
    assert ObjectifPOJ.objects.get(effectif_min=4).saison == "août, sept., oct., nov."
    # Réactiver un objectif qui chevaucherait est refusé.
    o = ObjectifPOJ.objects.get(effectif_min=4)
    client.post(_url("archiver", "poj", o.pk, cis=centre["cis"]))
    ObjectifPOJ.objects.create(cis=centre["cis"], type_engin=centre["type"], effectif_min=5, mois="000000010000")
    client.post(_url("archiver", "poj", o.pk, cis=centre["cis"]))
    o.refresh_from_db()
    assert not o.actif
    # Le calcul prend l'objectif du mois.
    tz = fuseau()
    for mois, attendu in ((3, 2), (8, 5)):
        jour = date(timezone.localdate().year, mois, 10)
        planning = Planning.objects.get_or_create(cis=centre["cis"], mois=jour.replace(day=1))[0]
        debut = datetime.combine(jour, time(7, 30), tzinfo=tz)
        c = Creneau.objects.create(
            planning=planning, modele=centre["jour"], debut=debut, fin=debut + timedelta(hours=12)
        )
        lignes = selectors.couverture_poj(centre["cis"].pk, [c])
        assert lignes[0].attendu == attendu * len(lignes[0].engins)
