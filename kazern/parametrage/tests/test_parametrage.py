"""Paramétrage : accès par rôle et périmètre, ajout, modification, archivage, journal."""

import pytest
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.comptes.models import Habilitation, Role
from kazern.materiel.models import Article, DotationType, Emplacement, Engin, StatutEngin, TypeEngin
from kazern.parametrage.referentiels import REFERENTIELS
from kazern.verifications.models import Gabarit

pytestmark = pytest.mark.django_db


@pytest.fixture
def donnees(org, fabrique):
    type_engin = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    return {
        "type": type_engin,
        "engin_a": Engin.objects.create(cis=org["a"], type=type_engin, indicatif="VSX A"),
        "engin_b": Engin.objects.create(cis=org["b"], type=type_engin, indicatif="VSX B"),
        "admin": fabrique.utilisateur(Role.ADMINISTRATEUR, sdis=org["sdis"]),
        "materiel": fabrique.utilisateur(Role.REFERENT_MATERIEL, cis=org["a"]),
        "chef": fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"]),
        "agent": fabrique.utilisateur(Role.AGENT, cis=org["a"]),
    }


def _url(nom, *args, cis=None):
    return reverse(f"parametrage:{nom}", args=args) + (f"?cis={cis.pk}" if cis else "")


def test_un_agent_n_a_pas_acces(client, donnees):
    connecter(client, donnees["agent"])
    assert client.get(_url("index")).status_code == 403
    assert client.get(_url("liste", "engins")).status_code == 403


def test_le_referent_materiel_ne_voit_que_ses_referentiels(client, donnees):
    connecter(client, donnees["materiel"])
    page = client.get(_url("index"))
    cles = {ref.cle for refs in page.context["groupes"].values() for ref in refs}
    assert {"articles", "emplacements", "dotations", "seuils", "gabarits", "planifications", "engins"} <= cles
    assert "types-engins" in cles  # P5.1 : le référent matériel gère aussi les types d'engins
    assert not cles & {"utilisateurs", "habilitations", "cis", "competences", "poj", "chefs", "groupes-garde"}
    assert client.get(_url("liste", "poj")).status_code == 403
    assert client.get(_url("liste", "habilitations")).status_code == 403


@pytest.mark.parametrize("ref", REFERENTIELS, ids=lambda r: r.cle)
def test_chaque_ecran_s_affiche_pour_l_administrateur(client, org, donnees, ref):
    connecter(client, donnees["admin"])
    assert client.get(_url("liste", ref.cle, cis=org["a"])).status_code == 200
    assert client.get(_url("nouveau", ref.cle, cis=org["a"])).status_code == 200


def test_ajout_d_un_article_journalise(client, org, donnees):
    connecter(client, donnees["materiel"])
    reponse = client.post(
        _url("nouveau", "articles"),
        {"code": "GANT", "libelle": "Gants nitrile", "categorie": "consommable", "unite": "boîte", "perissable": "on"},
    )
    assert reponse.status_code == 302
    article = Article.objects.get(code="GANT")
    assert article.sdis == org["sdis"] and article.perissable
    evenement = EvenementAudit.objects.get(objet_type="materiel.article", objet_id=str(article.pk))
    assert evenement.action == EvenementAudit.Action.CREATION and evenement.acteur == donnees["materiel"]


def test_code_en_double_refuse_sans_erreur_serveur(client, donnees):
    connecter(client, donnees["admin"])
    reponse = client.post(_url("nouveau", "types-engins"), {"code": "VSX", "libelle": "Doublon"})
    assert reponse.status_code == 200
    assert reponse.context["formulaire"].errors
    assert TypeEngin.objects.filter(code="VSX").count() == 1


def test_engin_du_centre_cree_puis_reforme_et_remis_en_service(client, org, donnees):
    connecter(client, donnees["chef"])
    reponse = client.post(
        _url("nouveau", "engins"),
        {"cis": org["a"].pk, "type": donnees["type"].pk, "indicatif": "VSX 2", "ordre": 2},
    )
    assert reponse.status_code == 302
    engin = Engin.objects.get(indicatif="VSX 2")
    assert engin.cis == org["a"]
    client.post(_url("archiver", "engins", engin.pk), {"cis": org["a"].pk})
    engin.refresh_from_db()
    assert engin.statut == StatutEngin.REFORME
    liste = client.get(_url("liste", "engins", cis=org["a"]))
    assert engin not in [ligne["objet"] for ligne in liste.context["lignes"]]
    client.post(_url("archiver", "engins", engin.pk), {"cis": org["a"].pk})
    engin.refresh_from_db()
    assert engin.statut == StatutEngin.EN_SERVICE


def test_pas_d_acces_aux_engins_d_un_autre_centre(client, org, donnees):
    connecter(client, donnees["chef"])
    assert client.get(_url("edition", "engins", donnees["engin_b"].pk, cis=org["a"])).status_code == 404
    assert client.get(_url("liste", "engins", cis=org["b"])).status_code == 403


def test_suppression_refusee_quand_des_donnees_sont_rattachees(client, donnees):
    connecter(client, donnees["admin"])
    client.post(_url("supprimer", "types-engins", donnees["type"].pk))
    assert TypeEngin.objects.filter(pk=donnees["type"].pk).exists()
    client.post(_url("archiver", "types-engins", donnees["type"].pk))
    donnees["type"].refresh_from_db()
    assert donnees["type"].actif is False


def test_suppression_d_une_ligne_de_dotation_libre(client, org, donnees):
    article = Article.objects.create(sdis=org["sdis"], code="O2", libelle="O2")
    dotation = DotationType.objects.create(
        type_engin=donnees["type"], article=article, quantite=2, emplacement="Cellule"
    )
    connecter(client, donnees["materiel"])
    assert client.get(_url("edition", "dotations", dotation.pk)).context["supprimable"]
    client.post(_url("supprimer", "dotations", dotation.pk))
    assert not DotationType.objects.filter(pk=dotation.pk).exists()
    assert EvenementAudit.objects.filter(action=EvenementAudit.Action.SUPPRESSION, objet_id=str(dotation.pk)).exists()


def test_seuil_sur_un_emplacement_d_un_autre_centre_refuse(client, org, donnees):
    article = Article.objects.create(sdis=org["sdis"], code="O2", libelle="O2")
    ailleurs = Emplacement.objects.create(cis=org["b"], libelle="Réserve B")
    connecter(client, donnees["materiel"])
    reponse = client.post(
        _url("nouveau", "seuils"), {"cis": org["a"].pk, "article": article.pk, "emplacement": ailleurs.pk, "minimum": 3}
    )
    assert reponse.status_code == 200 and "emplacement" in reponse.context["formulaire"].errors


def test_partie_de_verification_creee_avec_son_poste(client, org, donnees):
    connecter(client, donnees["materiel"])
    client.post(
        _url("nouveau", "gabarits"),
        {"cis": org["a"].pk, "nom": "VSX — cellule", "type_engin": donnees["type"].pk, "fonction": "equipier"},
    )
    gabarit = Gabarit.objects.get(nom="VSX — cellule")
    assert gabarit.fonction == "equipier" and gabarit.cis == org["a"]


def test_habilitation_attribuee_puis_retiree(client, org, donnees, fabrique):
    cible = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    connecter(client, donnees["admin"])
    reponse = client.post(
        _url("nouveau", "habilitations"),
        {"utilisateur": cible.pk, "role": Role.CHEF_GARDE, "cis": org["a"].pk, "debut": "2026-01-01"},
    )
    assert reponse.status_code == 302
    habilitation = Habilitation.objects.get(utilisateur=cible, role=Role.CHEF_GARDE)
    assert habilitation.cis == org["a"] and habilitation.sdis is None
    client.post(_url("archiver", "habilitations", habilitation.pk))
    habilitation.refresh_from_db()
    assert habilitation.fin == timezone.localdate()


def test_habilitation_sans_perimetre_couvre_le_sdis(client, org, donnees, fabrique):
    cible = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    connecter(client, donnees["admin"])
    client.post(
        _url("nouveau", "habilitations"), {"utilisateur": cible.pk, "role": Role.ENCADREMENT, "debut": "2026-01-01"}
    )
    assert Habilitation.objects.get(utilisateur=cible, role=Role.ENCADREMENT).sdis == org["sdis"]


def test_desactiver_un_utilisateur(client, donnees):
    connecter(client, donnees["admin"])
    client.post(_url("archiver", "utilisateurs", donnees["agent"].pk))
    donnees["agent"].refresh_from_db()
    assert donnees["agent"].is_active is False


def test_le_menu_propose_le_parametrage_aux_roles_concernes(client, donnees):
    for compte, attendu in (("admin", True), ("materiel", True), ("chef", True), ("agent", False)):
        connecter(client, donnees[compte])
        modules = {m.libelle for m in client.get(reverse("core:accueil")).context["modules_navigation"]}
        assert ("Paramétrage" in modules) is attendu, compte


def test_planification_ayant_produit_des_fiches_non_supprimable(client, org, donnees):
    from kazern.verifications import services
    from kazern.verifications.models import Fiche, Planification

    gabarit = services.creer_gabarit(org["sdis"], "VSX — partie conducteur", type_engin=donnees["type"])
    planification = Planification.objects.create(gabarit=gabarit, cis=org["a"], periodicite="quotidienne")
    connecter(client, donnees["materiel"])
    assert client.get(_url("edition", "planifications", planification.pk)).context["supprimable"]
    Fiche.objects.create(
        version=gabarit.versions.first(), cis=org["a"], planification=planification, prevue_le=timezone.localdate()
    )
    assert not client.get(_url("edition", "planifications", planification.pk)).context["supprimable"]
    client.post(_url("supprimer", "planifications", planification.pk))
    assert Planification.objects.filter(pk=planification.pk).exists()


def _poste(donnees, org):
    from kazern.competences.models import Competence
    from kazern.materiel.models import PosteArmement

    eq = Competence.objects.create(sdis=org["sdis"], code="EQX", libelle="Équipier X", categorie="emploi")
    poste = PosteArmement.objects.create(type_engin=donnees["type"], libelle="Équipier 1", fonction="equipier", ordre=3)
    poste.competences.add(eq)
    return poste, eq


def test_les_postes_se_modifient_depuis_la_fiche_du_type(client, org, donnees):
    """RF-33 / T109 : le nom d'un poste d'armement se modifie depuis le type d'engin, puis retour à la fiche."""
    poste, eq = _poste(donnees, org)
    connecter(client, donnees["chef"])
    fiche = _url("edition", "types-engins", donnees["type"].pk)
    page = client.get(fiche)
    assert page.status_code == 200
    contenu = page.content.decode()
    assert "Armement en personnel" in contenu and "Équipier 1" in contenu
    lien = reverse("parametrage:edition", args=["postes", poste.pk])
    assert lien in contenu

    reponse = client.post(
        lien,
        {
            "type_engin": donnees["type"].pk,
            "libelle": "Équipier BAT",
            "fonction": "equipier",
            "ordre": 3,
            "obligatoire": "on",
            "competences": [eq.pk],
            "retour": fiche,
        },
    )
    assert reponse.status_code == 302 and reponse["Location"] == fiche
    poste.refresh_from_db()
    assert poste.libelle == "Équipier BAT"
    assert EvenementAudit.objects.filter(objet_id=str(poste.pk), apres__libelle="Équipier BAT").exists()


def test_ajout_d_un_poste_depuis_la_fiche_du_type_pre_remplit_le_type(client, org, donnees):
    connecter(client, donnees["materiel"])
    page = client.get(_url("nouveau", "postes") + f"?type_engin={donnees['type'].pk}")
    assert page.status_code == 200
    assert page.context["formulaire"].initial.get("type_engin") == str(donnees["type"].pk)


def test_retour_externe_ignore(client, org, donnees):
    poste, eq = _poste(donnees, org)
    connecter(client, donnees["chef"])
    reponse = client.post(
        reverse("parametrage:edition", args=["postes", poste.pk]),
        {
            "type_engin": donnees["type"].pk,
            "libelle": "X",
            "fonction": "equipier",
            "ordre": 1,
            "competences": [eq.pk],
            "retour": "https://exemple.org/",
        },
    )
    assert reponse.status_code == 302 and reponse["Location"].startswith("/parametrage/postes")


def test_un_agent_ne_modifie_pas_les_postes(client, org, donnees):
    poste, _ = _poste(donnees, org)
    connecter(client, donnees["agent"])
    assert client.get(reverse("parametrage:edition", args=["postes", poste.pk])).status_code == 403
