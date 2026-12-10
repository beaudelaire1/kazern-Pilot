"""Module RH : visites, formations, habillement, dossier numérique, tableau de bord, rapports."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from conftest import connecter
from kazern.audit.models import EvenementAudit
from kazern.competences.models import Competence, CompetenceAgent, SeanceMaintien
from kazern.comptes.models import Role
from kazern.documents.models import DocumentCIS
from kazern.personnel import services as personnel
from kazern.personnel.models import Aptitude, Document, Engagement
from kazern.rh import dossier, formations, habillement, visites
from kazern.rh.models import (
    ArticleTenue,
    DemandeTenue,
    DetentionTenue,
    DotationTenue,
    Inscription,
    SessionFormation,
    StockTenue,
    TaillesAgent,
    VisiteMedicale,
)

AUJOURD_HUI = date(2026, 12, 9)


@pytest.fixture
def centre(org, fabrique):
    cis = org["a"]
    referent = fabrique.utilisateur(Role.REFERENT_APTITUDE, sdis=org["sdis"])
    rh = fabrique.utilisateur(Role.GESTIONNAIRE_RH, cis=cis)
    chef = fabrique.utilisateur(Role.CHEF_CENTRE, cis=cis)
    garde = fabrique.utilisateur(Role.CHEF_GARDE, cis=cis)
    compte = fabrique.utilisateur(Role.AGENT, cis=cis)
    sapeur = fabrique.agent(cis, utilisateur=compte, statut="spv")
    collegue = fabrique.agent(cis, statut="spp")
    ailleurs = fabrique.agent(org["b"])
    return {
        "cis": cis,
        "sdis": org["sdis"],
        "referent": referent,
        "rh": rh,
        "chef": chef,
        "garde": garde,
        "compte": compte,
        "sapeur": sapeur,
        "collegue": collegue,
        "ailleurs": ailleurs,
    }


def _aptitude(agent, referent, *, valide, visite=None, statut="apte_restrictions"):
    return personnel.saisir_aptitude(
        agent,
        referent,
        statut=statut,
        decide_le=AUJOURD_HUI - timedelta(days=300),
        valide_jusqu_au=valide,
        prochaine_visite=visite,
        fonctions_interdites=["conducteur"] if statut == "apte_restrictions" else [],
    )


# --- Visites médicales ------------------------------------------------------------------------------


def test_suivi_des_visites_par_echeance(centre):
    _aptitude(centre["sapeur"], centre["referent"], valide=AUJOURD_HUI + timedelta(days=20))
    lignes = {s.agent: s for s in visites.suivi([centre["sapeur"], centre["collegue"]], AUJOURD_HUI)}
    assert lignes[centre["collegue"]].categorie == visites.ECHUE  # aucune décision
    assert lignes[centre["sapeur"]].categorie == visites.SOUS_30
    assert lignes[centre["sapeur"]].decision == "Apte avec restrictions"
    _aptitude(
        centre["collegue"],
        centre["referent"],
        valide=AUJOURD_HUI + timedelta(days=200),
        visite=AUJOURD_HUI + timedelta(days=45),
        statut="apte",
    )
    assert visites.suivi([centre["collegue"]], AUJOURD_HUI)[0].categorie == visites.SOUS_60


def test_visite_convocation_puis_resultat_par_le_referent(client, centre):
    connecter(client, centre["rh"])
    rendez_vous = (timezone.localtime() + timedelta(days=10)).strftime("%Y-%m-%dT09:00")
    reponse = client.post(
        reverse("rh:planifier_visite", args=[centre["sapeur"].uid]),
        {"nature": "periodique", "rendez_vous": rendez_vous, "lieu": "Pôle santé", "commentaire": ""},
    )
    visite = VisiteMedicale.objects.get()
    assert reponse.status_code == 302
    reponse = client.post(reverse("rh:action_visite", args=[visite.uid, "convocation"]))
    visite.refresh_from_db()
    convocation = visite.convocation
    assert convocation.type == "convocation" and convocation.agent_concerne == centre["sapeur"]
    assert convocation.champs["lieu"] == "Pôle santé"
    assert reponse.url == reverse("documents:document", args=[convocation.uid])
    # Le RH ne saisit pas le résultat.
    page = client.get(reverse("rh:visite", args=[visite.uid])).content.decode()
    assert "Enregistrer la décision" not in page
    connecter(client, centre["referent"])
    client.post(
        reverse("rh:visite", args=[visite.uid]),
        {
            "statut": "apte_restrictions",
            "decide_le": "2026-12-09",
            "valide_jusqu_au": "2027-12-09",
            "prochaine_visite": "2027-11-09",
            "fonctions_interdites": "port de l'ARI",
        },
    )
    visite.refresh_from_db()
    assert visite.etat == VisiteMedicale.Etat.REALISEE
    assert visite.aptitude.fonctions_interdites == ["port de l'ARI"]
    # Le RH voit la décision et les dates, jamais les fonctions interdites.
    connecter(client, centre["rh"])
    page = client.get(reverse("rh:visite", args=[visite.uid])).content.decode()
    assert "Apte avec restrictions" in page and "ARI" not in page
    fiche = client.get(reverse("personnel:fiche", args=[centre["sapeur"].uid])).content.decode()
    assert "ARI" not in fiche


def test_resultat_refuse_a_qui_n_est_pas_referent(centre):
    visite = visites.planifier(
        VisiteMedicale(
            agent=centre["sapeur"], cis=centre["cis"], rendez_vous=timezone.now() + timedelta(days=2), lieu="CIS"
        ),
        centre["rh"],
    )
    with pytest.raises(PermissionError):
        visites.enregistrer_resultat(visite, centre["rh"], statut="apte", decide_le=AUJOURD_HUI)
    assert not Aptitude.objects.exists()


def test_visites_hors_role_refusees(client, centre):
    connecter(client, centre["garde"])
    assert client.get(reverse("rh:visites")).status_code == 403
    connecter(client, centre["rh"])
    assert client.get(reverse("rh:planifier_visite", args=[centre["ailleurs"].uid])).status_code == 403


# --- Formations -------------------------------------------------------------------------------------


@pytest.fixture
def competence(centre):
    return Competence.objects.create(
        sdis=centre["sdis"],
        code="SAP1",
        libelle="Secours à personne",
        categorie="emploi",
        duree_validite_mois=12,
        fmpa_heures=Decimal("10"),
    )


def _session(centre, competence, nature, **champs):
    debut = timezone.now() + timedelta(days=3)
    return formations.enregistrer_session(
        SessionFormation(
            cis=centre["cis"],
            nature=nature,
            competence=competence,
            intitule=f"Session {nature}",
            debut=debut,
            fin=debut + timedelta(hours=7),
            **champs,
        ),
        centre["chef"],
    )


def test_incomplets_et_concernes(centre, competence):
    CompetenceAgent.objects.create(
        agent=centre["sapeur"],
        competence=competence,
        obtenue_le=date(2020, 1, 1),
        derniere_validation=date(2024, 1, 1),
    )
    lignes = formations.incomplets([centre["sapeur"], centre["collegue"]], centre["cis"])
    assert [i.agent for i in lignes] == [centre["sapeur"]]
    assert {o.nature for o in lignes[0].manques} == {"recyclage", "fmpa"}
    session = _session(centre, competence, "recyclage")
    assert [a for a, _ in formations.concernes(session, [centre["sapeur"], centre["collegue"]])] == [centre["sapeur"]]


def test_cloture_reporte_recyclage_fmpa_et_formation_initiale(centre, competence):
    detenue = CompetenceAgent.objects.create(
        agent=centre["sapeur"],
        competence=competence,
        obtenue_le=date(2020, 1, 1),
        derniere_validation=date(2024, 1, 1),
    )
    recyclage = _session(centre, competence, "recyclage", places=1)
    with pytest.raises(ValidationError):
        formations.inscrire(recyclage, [centre["sapeur"], centre["collegue"]], centre["chef"])  # 1 place
    formations.inscrire(recyclage, [centre["sapeur"]], centre["chef"])
    bilan = formations.cloturer(recyclage, {centre["sapeur"].id}, centre["chef"])
    detenue.refresh_from_db()
    assert bilan == {"presents": 1, "absents": 0, "reportes": 1}
    assert detenue.derniere_validation == timezone.localtime(recyclage.fin).date()
    fmpa = _session(centre, competence, "fmpa", heures=Decimal("4"))
    formations.inscrire(fmpa, [centre["sapeur"], centre["collegue"]], centre["chef"])
    formations.cloturer(fmpa, {centre["sapeur"].id}, centre["chef"])
    assert SeanceMaintien.objects.get().heures == Decimal("4")
    assert Inscription.objects.get(session=fmpa, agent=centre["collegue"]).presence == "absent"
    # L'absence ressort dans les incomplets.
    initiale = _session(centre, competence, "initiale")
    formations.inscrire(initiale, [centre["collegue"]], centre["chef"])
    formations.cloturer(initiale, {centre["collegue"].id}, centre["chef"])
    assert CompetenceAgent.objects.filter(agent=centre["collegue"], competence=competence).exists()
    with pytest.raises(ValidationError):
        formations.cloturer(initiale, set(), centre["chef"])


def test_ecrans_formations(client, centre, competence):
    connecter(client, centre["chef"])
    debut = (timezone.localtime() + timedelta(days=5)).strftime("%Y-%m-%dT08:00")
    fin = (timezone.localtime() + timedelta(days=5)).strftime("%Y-%m-%dT17:00")
    reponse = client.post(
        reverse("rh:nouvelle_session"),
        {
            "nature": "recyclage",
            "competence": competence.pk,
            "intitule": "Recyclage SAP",
            "debut": debut,
            "fin": fin,
            "lieu": "CIS",
            "places": "",
            "heures": "0",
        },
    )
    session = SessionFormation.objects.get()
    assert reponse.status_code == 302
    client.post(reverse("rh:session", args=[session.uid]), {"agents": [str(centre["sapeur"].pk)]})
    assert session.inscriptions.count() == 1
    assert client.get(reverse("rh:formations")).status_code == 200
    connecter(client, centre["garde"])
    assert client.get(reverse("rh:formations")).status_code == 403


# --- Habillement ------------------------------------------------------------------------------------


@pytest.fixture
def tenue(centre):
    veste = ArticleTenue.objects.create(sdis=centre["sdis"], code="V", libelle="Veste F1", type_taille="veste")
    ceinturon = ArticleTenue.objects.create(sdis=centre["sdis"], code="C", libelle="Ceinturon", type_taille="unique")
    DotationTenue.objects.create(sdis=centre["sdis"], article=veste, quantite=2)
    DotationTenue.objects.create(sdis=centre["sdis"], article=veste, quantite=1, statut="spv")
    DotationTenue.objects.create(sdis=centre["sdis"], article=ceinturon, quantite=1)
    TaillesAgent.objects.create(agent=centre["sapeur"], veste="M")
    return {"veste": veste, "ceinturon": ceinturon}


def test_dotation_la_plus_precise_et_etat(centre, tenue):
    etats = {e.agent: e for e in habillement.etats([centre["sapeur"], centre["collegue"]], centre["sdis"])}
    sapeur, collegue = etats[centre["sapeur"]], etats[centre["collegue"]]
    assert [(a.code, q, t) for a, q, t in sapeur.manques] == [("C", 1, ""), ("V", 1, "M")]  # SPV : 1 veste
    assert dict((a.code, q) for a, q, _ in collegue.manques) == {"C": 1, "V": 2}
    assert collegue.tailles_manquantes == ["Veste"]


def test_cycle_complet_d_une_demande(centre, tenue):
    demande = habillement.demander(
        DemandeTenue(
            agent=centre["sapeur"], cis=centre["cis"], article=tenue["veste"], taille="m", quantite=1, motif="usure"
        ),
        centre["compte"],
    )
    assert demande.taille == "M"
    with pytest.raises(ValidationError):
        habillement.avancer(demande, DemandeTenue.Etat.DISPONIBLE, centre["rh"])  # rien en stock
    with pytest.raises(ValidationError):
        habillement.avancer(demande, DemandeTenue.Etat.DISTRIBUEE, centre["rh"])  # étape sautée
    habillement.avancer(demande, DemandeTenue.Etat.COMMANDEE, centre["rh"])
    habillement.avancer(demande, DemandeTenue.Etat.DISPONIBLE, centre["rh"])
    assert StockTenue.objects.get(article=tenue["veste"], taille="M").quantite == 1
    habillement.avancer(demande, DemandeTenue.Etat.DISTRIBUEE, centre["rh"])
    assert StockTenue.objects.get(article=tenue["veste"], taille="M").quantite == 0
    assert DetentionTenue.objects.get(agent=centre["sapeur"], article=tenue["veste"]).quantite == 1
    DetentionTenue.objects.create(agent=centre["sapeur"], article=tenue["veste"], taille="S", quantite=1)
    habillement.avancer(demande, DemandeTenue.Etat.RECUPEREE, centre["rh"], taille_rendue="s", remise_en_stock=True)
    assert DetentionTenue.objects.get(agent=centre["sapeur"], article=tenue["veste"], taille="S").quantite == 0
    assert StockTenue.objects.get(article=tenue["veste"], taille="S").quantite == 1
    assert list(demande.etapes.values_list("etat", flat=True)) == [
        "demandee",
        "commandee",
        "disponible",
        "distribuee",
        "recuperee",
    ]


def test_stock_jamais_negatif(centre, tenue):
    with pytest.raises(ValidationError):
        habillement.mouvement(centre["cis"], tenue["ceinturon"], "", -1, "rebut", centre["rh"])
    habillement.mouvement(centre["cis"], tenue["ceinturon"], "", 3, "entree", centre["rh"])
    assert StockTenue.objects.get().quantite == 3


def test_l_agent_demande_depuis_son_espace(client, centre, tenue):
    connecter(client, centre["compte"])
    reponse = client.post(
        reverse("rh:mes_tenues"),
        {"article": tenue["veste"].pk, "taille": "", "quantite": 1, "motif": "premiere", "precision": ""},
    )
    assert reponse.status_code == 302
    demande = DemandeTenue.objects.get()
    assert demande.taille == "M"  # taille de la fiche reprise
    assert client.get(reverse("rh:demande", args=[demande.uid])).status_code == 200
    assert client.post(reverse("rh:avancer_demande", args=[demande.uid]), {"etat": "commandee"}).status_code == 403
    client.post(reverse("rh:tailles", args=[centre["sapeur"].uid]), {"veste": "l", "retour": "mes_tenues"})
    assert TaillesAgent.objects.get(agent=centre["sapeur"]).veste == "L"
    assert client.get(reverse("rh:tailles", args=[centre["collegue"].uid])).status_code == 403


def test_ecrans_habillement(client, centre, tenue):
    connecter(client, centre["rh"])
    for nom in ("rh:habillement", "rh:stock", "rh:demandes"):
        assert client.get(reverse(nom)).status_code == 200
    client.post(reverse("rh:stock"), {"article": tenue["veste"].pk, "taille": "l", "nature": "entree", "quantite": 4})
    assert StockTenue.objects.get(taille="L").quantite == 4
    assert client.get(reverse("parametrage:liste", args=["dotations-tenue"])).status_code == 200


# --- Dossier numérique ------------------------------------------------------------------------------


def _piece(contenu=b"%PDF-1.4 arrete", nom="arrete.pdf", type_mime="application/pdf"):
    return SimpleUploadedFile(nom, contenu, content_type=type_mime)


def test_dossier_classe_et_journalise(client, centre):
    connecter(client, centre["rh"])
    client.post(
        reverse("rh:deposer_piece", args=[centre["sapeur"].uid]),
        {
            "type": "arrete_engagement",
            "titre": "Engagement 2021",
            "date_document": "2021-01-01",
            "echeance": "2026-01-01",
            "fichier": _piece(),
        },
    )
    document = Document.objects.get()
    assert document.type == "arrete_engagement"
    page = client.get(reverse("rh:dossier", args=[centre["sapeur"].uid])).content.decode()
    assert "Arrêté d&#x27;engagement" in page and "Expiré" in page
    assert EvenementAudit.objects.filter(action="consultation", objet_id=str(centre["sapeur"].pk)).exists()
    assert dossier.documents_expires([centre["sapeur"]], AUJOURD_HUI) == [document]


def test_dossier_refuse_un_faux_pdf(client, centre):
    connecter(client, centre["rh"])
    client.post(
        reverse("rh:deposer_piece", args=[centre["sapeur"].uid]),
        {"type": "autre", "titre": "Piège", "fichier": _piece(b"<html><script>", "x.pdf")},
    )
    assert not Document.objects.exists()


def test_acces_au_dossier(client, centre):
    connecter(client, centre["compte"])
    assert client.get(reverse("rh:mon_dossier")).status_code == 200
    assert client.get(reverse("rh:dossier", args=[centre["sapeur"].uid])).status_code == 200
    assert client.get(reverse("rh:dossier", args=[centre["collegue"].uid])).status_code == 403
    connecter(client, centre["garde"])
    assert client.get(reverse("rh:dossier", args=[centre["sapeur"].uid])).status_code == 403
    connecter(client, centre["chef"])
    assert client.get(reverse("rh:dossier", args=[centre["sapeur"].uid])).status_code == 200


# --- Tableau de bord et rapports --------------------------------------------------------------------


def test_tableau_de_bord(client, centre, tenue):
    Engagement.objects.create(
        agent=centre["sapeur"], debut=date(2022, 1, 1), fin=timezone.localdate() + timedelta(days=20)
    )
    habillement.demander(
        DemandeTenue(agent=centre["sapeur"], cis=centre["cis"], article=tenue["ceinturon"], quantite=1, motif="perte"),
        centre["compte"],
    )
    connecter(client, centre["rh"])
    page = client.get(reverse("rh:tableau"))
    s = page.context["s"]
    assert len(s.visites_echues) == 2 and len(s.engagements) == 1 and len(s.demandes) == 1
    assert len(s.tenues_incompletes) == 2
    connecter(client, centre["referent"])
    assert client.get(reverse("rh:tableau")).url == reverse("rh:aptitude")  # P8 : son tableau


@pytest.mark.parametrize("cle", ["effectifs", "aptitudes", "visites", "formations", "habillement"])
def test_rapports_excel_et_pdf(client, centre, tenue, cle):
    connecter(client, centre["chef"])
    excel = client.get(reverse("rh:rapport", args=[cle, "xlsx"]))
    assert excel.content[:2] == b"PK"
    pdf = client.get(reverse("rh:rapport", args=[cle, "pdf"]))
    assert pdf.content.startswith(b"%PDF")
    assert EvenementAudit.objects.filter(action="export").count() == 2


def test_rapport_des_effectifs(centre):
    from kazern.rh.rapports import effectifs

    entetes, lignes = effectifs([centre["cis"].pk], centre["sdis"], None)
    assert entetes[-1] == "Total" and lignes[-1][-1] == 2


def test_rapports_rh_dans_l_ecran_d_export(centre):
    from kazern.echanges.exports import EXPORTS

    assert {"rh-effectifs", "rh-visites", "rh-formations", "rh-habillement"} <= set(EXPORTS)


def test_convocation_documents_inchangee(centre):
    """La convocation de visite passe par l'application documents (numérotée à la diffusion)."""
    visite = visites.planifier(
        VisiteMedicale(
            agent=centre["sapeur"], cis=centre["cis"], rendez_vous=timezone.now() + timedelta(days=2), lieu="CIS"
        ),
        centre["rh"],
    )
    document = visites.generer_convocation(visite, centre["rh"])
    assert document.etat == DocumentCIS.Etat.BROUILLON and document.reference == ""
    assert visites.generer_convocation(visite, centre["rh"]) == document  # pas de doublon
