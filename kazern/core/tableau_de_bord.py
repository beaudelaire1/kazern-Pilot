"""Tableau de bord propre à chaque profil (rôles détenus et poste tenu sur la garde en cours).

Chaque profil reçoit des tuiles (indicateurs chiffrés) et des blocs (listes courtes avec un lien
vers l'écran qui permet d'agir). Les rôles se cumulent : un chef de centre qui est aussi de garde
voit sa garde puis son centre.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from kazern.comptes.models import Role
from kazern.comptes.perimetre import cis_accessibles, pilote_le_centre, roles_directs, roles_effectifs

FENETRE_PEREMPTION = 30
FENETRE_ECHEANCES = 60


@dataclass
class Ligne:
    texte: str
    detail: str = ""
    url: str = ""
    etat: str = ""
    etat_libelle: str = ""


@dataclass
class Bloc:
    titre: str
    icone: str
    lignes: list[Ligne] = field(default_factory=list)
    vide: str = ""
    lien: str = ""
    lien_libelle: str = ""


@dataclass
class Tuile:
    libelle: str
    icone: str
    valeur: object
    etat: str = "ok"
    etat_libelle: str = ""
    url: str = ""
    tendance: str = ""  # « +4 pts par rapport à la période précédente »
    sens: str = ""  # hausse, baisse, stable


@dataclass
class TableauDeBord:
    profil: str
    sous_titre: str = ""
    agent: object = None
    tuiles: list[Tuile] = field(default_factory=list)
    blocs: list[Bloc] = field(default_factory=list)
    pilotage: bool = False  # poste de pilotage du chef de centre (P6)
    poj: list = field(default_factory=list)
    poj_configure: bool = False
    actions: list = field(default_factory=list)
    cockpit: dict = field(default_factory=dict)  # poste de pilotage refondu (P10.2)
    # Contextes d'éligibilité et règles déjà chargés par un bloc, réutilisés par les suivants
    # (une seule lecture par page). Non affichés.
    contextes: dict = field(default_factory=dict, repr=False)
    regles: dict | None = field(default=None, repr=False)


def _quand(instant) -> str:
    """« dimanche 13/12 à 07:30 », en français quelle que soit la langue du système."""
    return date_format(timezone.localtime(instant), "l d/m à H:i")


def _url(nom: str, *args, cis=None) -> str:
    url = reverse(nom, args=args)
    return f"{url}?cis={cis.pk}" if cis is not None else url


def _cis_de_travail(request, roles):
    """Le CIS retenu dans la session s'il est dans le périmètre, sinon le premier."""
    from kazern.organisation.models import CIS

    ids = cis_accessibles(request.user, roles)
    if not ids:
        return None
    voulu = request.session.get("kp_cis")
    return CIS.objects.select_related("groupement").get(pk=voulu if voulu in ids else min(ids))


def garde_en_cours(agent):
    """Le poste que l'agent tient en ce moment, sur un planning publié."""
    from kazern.planning.models import AffectationGarde, Planning

    if agent is None:
        return None
    maintenant = timezone.now()
    return (
        AffectationGarde.objects.filter(agent=agent, debut__lte=maintenant, fin__gt=maintenant)
        .exclude(creneau__planning__etat=Planning.Etat.BROUILLON)
        .select_related("creneau__modele", "creneau__planning__cis", "engin__type", "poste")
        .order_by("debut")
        .first()
    )


# --- Garde en cours : conducteur, équipier, chef d'agrès ------------------------------------------


def _etat_fiche(fiche, maintenant) -> tuple[str, str]:
    if fiche.statut == fiche.Statut.SIGNEE:
        return ("alerte", f"{fiche.nb_non_conformes} NOK") if fiche.nb_non_conformes else ("ok", "Conforme")
    if fiche.en_retard(maintenant):
        return "alerte", "En retard"
    return "a_faire", "À faire"


def _ligne_fiche(fiche, maintenant, saisir: bool) -> Ligne:
    etat, libelle = _etat_fiche(fiche, maintenant)
    nom = "verifications:saisie" if saisir and fiche.statut == fiche.Statut.A_FAIRE else "verifications:fiche"
    detail = fiche.poste_libelle + (f" · {fiche.assignee_a}" if fiche.assignee_a else "")
    return Ligne(fiche.version.gabarit.nom, detail, _url(nom, fiche.uid), etat, libelle)


def _fiches_du_creneau(creneau, engin=None):
    from kazern.verifications.models import Fiche

    fiches = Fiche.objects.filter(creneau=creneau).exclude(statut=Fiche.Statut.ANNULEE)
    if engin is not None:
        fiches = fiches.filter(engin=engin)
    return list(fiches.select_related("version__gabarit", "planification", "assignee_a", "engin"))


def _blocs_de_garde(tableau, garde, agent, utilisateur):
    from kazern.materiel.models import Anomalie, Fonction
    from kazern.materiel.services import lots_a_surveiller
    from kazern.verifications import services as verifs

    maintenant = timezone.now()
    engin, creneau = garde.engin, garde.creneau
    fonction = garde.poste.fonction if garde.poste else ""
    cis = creneau.planning.cis
    fiches = _fiches_du_creneau(creneau, engin)
    postes = verifs.postes_tenus(agent, [creneau.pk])
    miennes = [f for f in fiches if verifs.fiche_de_l_agent(f, agent, postes)]

    tableau.blocs.append(
        Bloc(
            "Ma vérification" if len(miennes) <= 1 else "Mes vérifications",
            "liste",
            [_ligne_fiche(f, maintenant, True) for f in miennes],
            vide="Aucune partie de vérification ne revient à votre poste sur cette garde.",
            lien=_url("verifications:a_faire", cis=cis),
            lien_libelle="Toutes les vérifications",
        )
    )
    if fonction == Fonction.CHEF_AGRES and engin is not None:
        tableau.blocs.append(
            Bloc(
                f"Toutes les parties du {engin}",
                "engin",
                [_ligne_fiche(f, maintenant, True) for f in fiches],
                vide="Aucune vérification planifiée pour cet engin sur la garde.",
                lien=_url("materiel:engin", engin.pk),
                lien_libelle="Fiche de l'engin",
            )
        )
        tableau.blocs.append(_rapports_a_rediger(utilisateur, cis))
    if fonction == Fonction.CONDUCTEUR and engin is not None:
        anomalies = Anomalie.objects.filter(engin=engin, statut__in=ANOMALIES_OUVERTES).order_by("-cree_le")[:6]
        tableau.blocs.append(
            Bloc(
                f"Anomalies du {engin}",
                "alerte",
                [
                    Ligne(
                        a.titre,
                        a.get_statut_display(),
                        _url("materiel:anomalie", a.pk),
                        "alerte",
                        a.get_priorite_display(),
                    )
                    for a in anomalies
                ],
                vide="Aucune anomalie ouverte sur cet engin.",
                lien=_url("materiel:anomalies", cis=cis),
                lien_libelle="Toutes les anomalies",
            )
        )
    if fonction in (Fonction.EQUIPIER, Fonction.CHEF_EQUIPE) and engin is not None:
        lots = lots_a_surveiller(engin.emplacements.all(), horizon=FENETRE_PEREMPTION)
        tableau.blocs.append(
            Bloc(
                f"Péremptions du {engin}",
                "horloge",
                [_ligne_lot(lot) for lot in lots[:8]],
                vide=f"Rien ne périme dans les {FENETRE_PEREMPTION} prochains jours dans les coffres de l'engin.",
                lien=_url("materiel:peremptions", cis=cis),
                lien_libelle="Toutes les péremptions",
            )
        )


ANOMALIES_OUVERTES = ("ouverte", "transmise", "en_cours")


def _ligne_lot(lot) -> Ligne:
    jours = lot["jours"]
    etat, libelle = ("alerte", "Périmé") if jours < 0 else ("attente", f"J-{jours}")
    detail = f"{lot['emplacement']} · {lot['quantite']} · {lot['peremption']:%d/%m/%Y}"
    return Ligne(lot["article"].libelle, detail, "", etat, libelle)


def _rapports_a_rediger(utilisateur, cis) -> Bloc:
    from kazern.registre.models import Rapport
    from kazern.registre.services import redacteurs

    rapports = (
        Rapport.objects.filter(intervention__cis=cis, statut=Rapport.Statut.BROUILLON)
        .select_related("intervention", "engin")
        .order_by("intervention__alerte")
    )
    lignes = [
        Ligne(
            f"{r.intervention.get_nature_display()} · {r.intervention.commune}",
            f"{r.engin or ''} · {timezone.localtime(r.intervention.alerte):%d/%m %H:%M}",
            _url("registre:rapport", r.pk),
            "a_faire",
            "À rédiger",
        )
        for r in rapports
        if utilisateur in redacteurs(r)
    ]
    return Bloc(
        "Mes rapports d'intervention à rédiger",
        "registre",
        lignes[:6],
        vide="Aucun rapport n'attend votre rédaction.",
        lien=_url("registre:registre", cis=cis),
        lien_libelle="Registre",
    )


# --- Chef de garde --------------------------------------------------------------------------------


def _chef_de_garde(tableau, cis):
    from kazern.planning.models import AffectationGarde, Confirmation
    from kazern.registre.models import Passation
    from kazern.registre.services import rapports_a_traiter
    from kazern.verifications import services as verifs
    from kazern.verifications.models import Fiche

    maintenant = timezone.now()
    creneau = verifs.creneau_en_cours(cis, maintenant)
    presents = AffectationGarde.objects.filter(creneau=creneau).count() if creneau else 0
    tableau.tuiles.append(
        Tuile(
            "Garde du jour",
            "calendrier",
            presents,
            "ok" if creneau else "inactif",
            f"{creneau.modele.code} · {presents} agent{'s' if presents > 1 else ''}"
            if creneau
            else "Pas de garde publiée",
            _url("planning:jour", cis=cis),
        )
    )
    attente = Confirmation.objects.filter(
        creneau__planning__cis=cis, etat=Confirmation.Etat.ATTENTE, debut__gte=maintenant
    ).count()
    tableau.tuiles.append(
        Tuile(
            "Confirmations en attente",
            "coche",
            attente,
            "attente" if attente else "ok",
            "À relancer" if attente else "Toutes reçues",
            _url("confirmations:suivi", cis=cis),
        )
    )
    a_faire = Fiche.objects.filter(cis=cis, statut=Fiche.Statut.A_FAIRE, prevue_le__lte=timezone.localdate())
    retard = a_faire.filter(echeance__lt=maintenant).count()
    tableau.tuiles.append(
        Tuile(
            "Vérifications à faire",
            "liste",
            a_faire.count(),
            "alerte" if retard else "ok",
            f"{retard} en retard" if retard else "Aucun retard",
            _url("verifications:a_faire", cis=cis),
        )
    )
    a_valider = rapports_a_traiter([cis.pk])["a_valider"]
    tableau.tuiles.append(
        Tuile(
            "Rapports à valider",
            "registre",
            a_valider,
            "a_faire" if a_valider else "ok",
            "En attente de vous" if a_valider else "Rien à valider",
            _url("registre:a_valider", cis=cis),
        )
    )
    passation = Passation.objects.filter(cis=cis).select_related("auteur", "recue_par").first()
    lignes = []
    if passation:
        recue = f"reçue par {passation.recue_par}" if passation.recue_par else "pas encore reçue"
        lignes.append(
            Ligne(
                passation.points[:140] + ("…" if len(passation.points) > 140 else ""),
                f"{timezone.localtime(passation.horodatage):%d/%m %H:%M} · {passation.auteur} · {recue}",
                _url("registre:passation", cis=cis),
                "ok" if passation.recue_par else "attente",
                "Reçue" if passation.recue_par else "À accuser",
            )
        )
    tableau.blocs.append(
        Bloc(
            "Dernière passation",
            "message",
            lignes,
            vide="Aucune passation enregistrée.",
            lien=_url("registre:passation", cis=cis),
            lien_libelle="Passation de garde",
        )
    )


# --- Chef de centre -------------------------------------------------------------------------------


def _pluriel(n: int, singulier: str, pluriel: str | None = None) -> str:
    return f"{n} {singulier if n <= 1 else (pluriel or singulier + 's')}"


def _noms(agents, nombre: int = 4) -> str:
    agents = list(agents)
    return ", ".join(a.nom.upper() for a in agents[:nombre]) + ("…" if len(agents) > nombre else "")


GRAVITES = {"critique": 0, "haute": 1, "moyenne": 2}


def _serie_interventions(cis, mois, nombre: int = 6) -> list[int]:
    """Interventions des `nombre` derniers mois, du plus ancien au mois en cours (1 requête)."""
    from django.db.models import Count
    from django.db.models.functions import TruncMonth

    from kazern.registre.models import Intervention

    debut = mois
    for _ in range(nombre - 1):
        debut = (debut - timedelta(days=1)).replace(day=1)
    comptes = {
        timezone.localtime(ligne["m"]).date().replace(day=1) if hasattr(ligne["m"], "tzinfo") else ligne["m"]: ligne[
            "n"
        ]
        for ligne in Intervention.objects.filter(
            cis=cis, alerte__gte=datetime.combine(debut, datetime.min.time(), tzinfo=timezone.get_current_timezone())
        )
        .annotate(m=TruncMonth("alerte"))
        .values("m")
        .annotate(n=Count("pk"))
    }
    serie, courant = [], debut
    for _ in range(nombre):
        serie.append(comptes.get(courant, 0))
        courant = (courant + timedelta(days=32)).replace(day=1)
    return serie


def _chef_de_centre(tableau, cis, utilisateur):
    """Poste de pilotage du chef de centre (P6, refondu en P10.2).

    Une ligne de KPI cliquables, le POJ sur 8 jours en frise par type d'engin, les engins en cartes,
    les alertes triées par gravité, les décisions à prendre avec leurs gestes directs, la RH du centre
    et les actions rapides. Aucun geste de terrain (P6.1) : ni vérification ni garde.
    """
    from kazern.competences.selectors import charger_contextes, charger_regles
    from kazern.core import cockpit
    from kazern.materiel.models import Anomalie
    from kazern.personnel import selectors as personnel
    from kazern.planning.models import Planning
    from kazern.registre.services import total_interventions
    from kazern.rh import habillement, visites
    from kazern.rh.formations import incomplets
    from kazern.verifications.models import Fiche

    aujourd_hui = timezone.localdate()
    maintenant = timezone.now()
    mois = aujourd_hui.replace(day=1)
    tableau.pilotage = True
    tableau.sous_titre = f"{cis.nom} · {aujourd_hui:%d/%m/%Y}"
    tableau.actions = cockpit.actions(cis)
    c = tableau.cockpit = {}

    # POJ : 8 jours, en frise par type d'engin.
    tableau.poj, tableau.poj_configure = cockpit.poj(cis)
    c["frise_types"], c["frise"] = cockpit.frise(tableau.poj)
    trous_semaine = sum(j.manque for j in tableau.poj)
    aujourd = c["frise"][0] if c["frise"] else None
    tenus = sum(1 for x in aujourd.cases if x.etat == "ok") if aujourd else 0
    suivis = sum(1 for x in aujourd.cases if x.etat != "vide") if aujourd else 0

    # Engins.
    disponibles, indisponibles = cockpit.engins(cis)
    c["engins"] = sorted(disponibles + indisponibles, key=lambda e: (e.ordre, e.indicatif))

    # Alertes triées par gravité.
    alertes = []
    for e in indisponibles:
        alertes.append(
            {
                "gravite": "haute",
                "icone": "engin",
                "titre": f"{e.indicatif} {e.get_statut_display().lower()}",
                "detail": " · ".join(
                    x
                    for x in (
                        e.motif_indisponibilite,
                        f"retour prévu le {e.retour_prevu:%d/%m}" if e.retour_prevu else "",
                    )
                    if x
                )
                or "Motif non précisé",
                "url": _url("materiel:engin", e.pk),
            }
        )
    for an in (
        Anomalie.objects.filter(cis=cis, priorite=Anomalie.Priorite.CRITIQUE)
        .exclude(statut=Anomalie.Statut.CLOTUREE)
        .select_related("engin")[:4]
    ):
        alertes.append(
            {
                "gravite": "critique",
                "icone": "alerte",
                "titre": an.titre,
                "detail": f"Anomalie critique · {an.engin or 'centre'}",
                "url": _url("materiel:anomalie", an.pk),
            }
        )
    retard = Fiche.objects.filter(cis=cis, statut=Fiche.Statut.A_FAIRE, echeance__lt=maintenant).count()
    if retard:
        alertes.append(
            {
                "gravite": "moyenne",
                "icone": "liste",
                "titre": f"{_pluriel(retard, 'vérification')} en retard",
                "detail": "Échéance dépassée · suivie par le chef de garde et le référent matériel",
                "url": "",
            }
        )
    agents = list(personnel.agents_du_cis({cis.pk}).prefetch_related("titres__type", "engagements"))
    if agents:
        tableau.contextes = charger_contextes([a.id for a in agents])
        tableau.regles = charger_regles(agents[0].sdis_id)
    manques = incomplets(agents, cis, aujourd_hui, contextes=tableau.contextes, regles=tableau.regles)
    bloques = [i for i in manques if i.postes_perdus]
    if bloques:
        alertes.append(
            {
                "gravite": "haute",
                "icone": "diplome",
                "titre": f"{_pluriel(len(bloques), 'agent')} {'privés' if len(bloques) > 1 else 'privé'} de poste",
                "detail": "Compétence expirée : "
                + ", ".join(f"{i.agent.nom.upper()} ({i.postes_perdus[0][0]})" for i in bloques[:3])
                + ("…" if len(bloques) > 3 else ""),
                "url": _url("rh:formations"),
            }
        )
    if tableau.poj_configure and trous_semaine:
        jours_trous = [ligne for ligne in c["frise"] if ligne.manque]
        alertes.append(
            {
                "gravite": "critique" if jours_trous and jours_trous[0].aujourdhui else "haute",
                "icone": "poj",
                "titre": f"POJ non tenu {_pluriel(len(jours_trous), 'jour')} sur 8",
                "detail": ", ".join(
                    f"{date_format(ligne.jour, 'D j')} (−{ligne.manque})".lower() for ligne in jours_trous[:4]
                ),
                "url": "#poj",
            }
        )
    alertes.sort(key=lambda x: GRAVITES[x["gravite"]])
    c["alertes"] = alertes
    critiques = sum(1 for x in alertes if x["gravite"] == "critique")

    # Décisions à prendre, objet par objet, avec gestes directs.
    c["decisions"], c["decisions_total"] = cockpit.decisions(cis, utilisateur)

    # KPI.
    serie = _serie_interventions(cis, mois)
    jour_equivalent = min(aujourd_hui.day, (mois - timedelta(days=1)).day)
    mois_precedent = (mois - timedelta(days=1)).replace(day=1)
    precedent = total_interventions(cis, mois_precedent, mois_precedent.replace(day=jour_equivalent))
    ecart = serie[-1] - precedent
    planning = Planning.objects.filter(cis=cis, mois=mois).first()
    publie = planning is not None and planning.etat != Planning.Etat.BROUILLON
    c["kpis"] = [
        {
            "libelle": "POJ aujourd'hui",
            "icone": "poj",
            "valeur": tenus if tableau.poj_configure else "—",
            "unite": f"/{suivis} types tenus" if tableau.poj_configure else "",
            "ton": ("alerte" if suivis and tenus < suivis else "ok") if tableau.poj_configure else "attente",
            "detail": (
                f"{_pluriel(trous_semaine, 'poste')} {'manquants' if trous_semaine > 1 else 'manquant'} sur 8 jours"
                if trous_semaine
                else "Tenu sur 8 jours"
            )
            if tableau.poj_configure
            else "Effectifs minimaux à saisir",
            "serie": [j.manque for j in tableau.poj] if tableau.poj_configure and trous_semaine else None,
            "libelle_serie": "Postes manquants jour par jour sur 8 jours",
            "url": "#poj" if tableau.poj_configure else _url("parametrage:liste", "poj", cis=cis),
        },
        {
            "libelle": "Engins disponibles",
            "icone": "engin",
            "valeur": len(disponibles),
            "unite": f"/{len(disponibles) + len(indisponibles)}",
            "ton": "alerte" if indisponibles else "ok",
            "detail": ("Indisponibles : " + ", ".join(e.indicatif for e in indisponibles[:3]))
            if indisponibles
            else "Tout le parc est en service",
            "url": _url("materiel:parc", cis=cis),
        },
        {
            "libelle": "Alertes critiques",
            "icone": "alerte",
            "valeur": critiques,
            "unite": f"/{len(alertes)}" if alertes else "",
            "ton": "alerte" if critiques else ("attente" if alertes else "ok"),
            "detail": "Toutes alertes confondues" if alertes else "Aucune alerte",
            "url": "#alertes",
        },
        {
            "libelle": "Décisions en attente",
            "icone": "coche",
            "valeur": c["decisions_total"],
            "ton": "attente" if c["decisions_total"] else "ok",
            "detail": "Échanges, rapports, documents, demandes" if c["decisions_total"] else "Rien ne vous attend",
            "url": "#decisions",
        },
        {
            "libelle": "Interventions du mois",
            "icone": "registre",
            "valeur": serie[-1],
            "ton": "neutre",
            "tendance": f"{ecart:+d}" if ecart else "=",
            "sens_tendance": "neutre",
            "detail": "vs même date du mois dernier",
            "serie": serie,
            "libelle_serie": "Interventions des 6 derniers mois : " + ", ".join(str(n) for n in serie),
            "url": _url("registre:statistiques", cis=cis),
        },
        {
            "libelle": "Planning du mois",
            "icone": "calendrier",
            "valeur": planning.get_etat_display() if planning else "Absent",
            "ton": "ok" if publie else "attente",
            "detail": "Visible des agents" if publie else "À relire et publier",
            "url": _url("planning:calendrier", cis=cis),
        },
    ]

    # Ressources humaines : visites, formations, tenues, échéances.
    suivi = visites.suivi(agents, aujourd_hui)
    echues = [v.agent for v in suivi if v.categorie == visites.ECHUE]
    proches = [v.agent for v in suivi if v.categorie == visites.SOUS_30]
    tenues = [e for e in habillement.etats(agents, cis.groupement.sdis) if not e.complet]
    echeances = personnel.echeances(agents, 30, regles=tableau.regles)
    depassees = sum(e["jours"] < 0 for e in echeances)
    rh = []
    if echues:
        rh.append(
            Ligne(
                f"{_pluriel(len(echues), 'visite')} {'échues' if len(echues) > 1 else 'échue'}",
                _noms(echues),
                _url("rh:visites"),
                "alerte",
                "Échue",
            )
        )
    if proches:
        rh.append(
            Ligne(
                f"{_pluriel(len(proches), 'visite')} à moins de 30 jours",
                _noms(proches),
                _url("rh:visites"),
                "attente",
                "À planifier",
            )
        )
    if manques:
        rh.append(
            Ligne(
                f"{_pluriel(len(manques), 'agent')} en formation incomplète",
                "Recyclage, FMPA ou session manquée : " + _noms(i.agent for i in manques),
                _url("rh:formations"),
                "attente",
                "Incomplet",
            )
        )
    if tenues:
        rh.append(
            Ligne(
                f"{_pluriel(len(tenues), 'dotation')} de tenue {'incomplètes' if len(tenues) > 1 else 'incomplète'}",
                _noms(e.agent for e in tenues),
                _url("rh:habillement"),
                "attente",
                "Tenues",
            )
        )
    if echeances:
        rh.append(
            Ligne(
                f"{_pluriel(len(echeances), 'échéance')} à 30 jours",
                f"{depassees} dépassée{'s' if depassees > 1 else ''}" if depassees else "Aucune dépassée",
                _url("personnel:echeances"),
                "alerte" if depassees else "attente",
                "Échéances",
            )
        )
    tableau.blocs.append(
        Bloc(
            "Ressources humaines",
            "personnes",
            rh,
            vide="Visites, formations, tenues et échéances à jour.",
            lien=_url("rh:tableau"),
            lien_libelle="Tableau RH",
        )
    )


# --- Référent matériel ----------------------------------------------------------------------------


def _referent_materiel(tableau, cis):
    from kazern.materiel.models import Anomalie, Emplacement
    from kazern.materiel.services import etat_des_stocks, lots_a_surveiller

    anomalies = Anomalie.objects.filter(cis=cis, statut__in=ANOMALIES_OUVERTES).select_related("engin")
    emplacements = Emplacement.objects.filter(cis=cis)
    lots = lots_a_surveiller(emplacements, horizon=FENETRE_PEREMPTION)
    sous_seuil = [ligne for ligne in etat_des_stocks(emplacements) if ligne.sous_seuil]
    tableau.tuiles += [
        Tuile(
            "Anomalies ouvertes",
            "alerte",
            anomalies.count(),
            "alerte" if anomalies.exists() else "ok",
            "À suivre" if anomalies.exists() else "Aucune",
            _url("materiel:anomalies", cis=cis),
        ),
        Tuile(
            f"Péremptions à {FENETRE_PEREMPTION} jours",
            "horloge",
            len(lots),
            "alerte" if any(lot["jours"] < 0 for lot in lots) else ("attente" if lots else "ok"),
            "Dont des lots périmés" if any(lot["jours"] < 0 for lot in lots) else "À anticiper",
            _url("materiel:peremptions", cis=cis),
        ),
        Tuile(
            "Stocks sous le seuil",
            "boite",
            len(sous_seuil),
            "alerte" if sous_seuil else "ok",
            "À réapprovisionner" if sous_seuil else "Au-dessus des seuils",
            _url("materiel:stocks", cis=cis),
        ),
    ]
    tableau.blocs.append(
        Bloc(
            "Anomalies ouvertes",
            "alerte",
            [
                Ligne(
                    a.titre,
                    f"{a.engin or 'Centre'} · {a.get_statut_display()}",
                    _url("materiel:anomalie", a.pk),
                    "alerte" if a.priorite in ("haute", "critique") else "attente",
                    a.get_priorite_display(),
                )
                for a in anomalies.order_by("-cree_le")[:6]
            ],
            vide="Aucune anomalie ouverte.",
            lien=_url("materiel:anomalies", cis=cis),
            lien_libelle="Toutes les anomalies",
        )
    )
    tableau.blocs.append(
        Bloc(
            "Stocks sous le seuil",
            "boite",
            [
                Ligne(
                    s.article.libelle,
                    f"{s.emplacement} · {s.quantite} pour {s.minimum} minimum",
                    "",
                    "alerte",
                    "Sous le seuil",
                )
                for s in sous_seuil[:6]
            ],
            vide="Tous les stocks sont au-dessus de leur seuil.",
            lien=_url("materiel:stocks", cis=cis),
            lien_libelle="Stocks",
        )
    )


# --- RH et aptitude -------------------------------------------------------------------------------


def _echeances(tableau, utilisateur, roles, natures=None, titre="Échéances à venir"):
    from kazern.personnel import selectors as personnel

    agents = personnel.agents_du_cis(cis_accessibles(utilisateur, roles)).prefetch_related(
        "titres__type", "engagements"
    )
    echeances = personnel.echeances(agents, FENETRE_ECHEANCES)
    if natures:
        echeances = [e for e in echeances if e["nature"] in natures]
    echeances.sort(key=lambda e: e["date"])
    depassees = sum(e["jours"] < 0 for e in echeances)
    tableau.tuiles.append(
        Tuile(
            f"Échéances à {FENETRE_ECHEANCES} jours",
            "horloge",
            len(echeances),
            "alerte" if depassees else ("attente" if echeances else "ok"),
            f"{depassees} dépassée{'s' if depassees > 1 else ''}" if depassees else "Aucune dépassée",
            _url("personnel:echeances") if Role.GESTIONNAIRE_RH in roles_effectifs(utilisateur) else "",
        )
    )
    tableau.blocs.append(
        Bloc(
            titre,
            "horloge",
            [
                Ligne(
                    f"{e['agent']}",
                    f"{e['libelle']} · {e['date']:%d/%m/%Y}",
                    _url("personnel:fiche", e["agent"].uid),
                    "alerte" if e["jours"] < 0 else ("attente" if e["jours"] <= 30 else "ok"),
                    "Dépassée" if e["jours"] < 0 else f"J-{e['jours']}",
                )
                for e in echeances[:8]
            ],
            vide=f"Aucune échéance dans les {FENETRE_ECHEANCES} prochains jours.",
        )
    )


def _referent_aptitude(tableau, cis):
    """Accueil du référent SSSM (P8) : indicateurs d'aptitude et accès au tableau détaillé, réservé à ce profil."""
    from kazern.core.cockpit import Action
    from kazern.rh import aptitude
    from kazern.rh.tableau import agents_du_centre

    synthese = aptitude.synthese(cis, agents_du_centre(cis))
    lien = _url("rh:aptitude")
    tableau.sous_titre = f"{cis.nom} · suivi de l'aptitude"
    tableau.actions = [
        Action("Tableau aptitude", "aptitude", lien, "Restrictions, inaptitudes, historique"),
        Action("Visites échues", "alerte", _url("rh:visites") + "?vue=echues", "Voir et faire planifier"),
        Action("Rendez-vous", "calendrier", _url("rh:visites") + "?vue=30", "Visites des 30 prochains jours"),
        Action("Saisir une décision", "identite", _url("personnel:annuaire"), "Depuis la fiche de l'agent"),
    ]
    n = len(synthese.echues)
    tableau.tuiles += [
        Tuile("Visites échues", "alerte", n, "alerte" if n else "ok", "À reconvoquer" if n else "Aucune", lien),
        Tuile(
            f"Échéances à {aptitude.HORIZON_A_VENIR} jours",
            "horloge",
            len(synthese.a_venir),
            "attente" if synthese.a_venir else "ok",
            "À planifier" if synthese.a_venir else "Aucune",
            _url("rh:visites") + "?vue=30",
        ),
        Tuile(
            "Inaptitudes temporaires",
            "horloge",
            len(synthese.inaptes_temporaires),
            "attente" if synthese.inaptes_temporaires else "ok",
            "Reprise à prévoir" if synthese.inaptes_temporaires else "Aucune",
            lien,
        ),
        Tuile(
            "Restrictions en cours",
            "stethoscope",
            len(synthese.restrictions),
            "attente" if synthese.restrictions else "ok",
            "Postes touchés" if synthese.restrictions else "Aucune",
            lien,
        ),
        Tuile(
            "Convocations à envoyer",
            "document",
            len(synthese.convocations),
            "a_faire" if synthese.convocations else "ok",
            "Sans convocation diffusée" if synthese.convocations else "À jour",
            _url("rh:visites"),
        ),
    ]


# --- Agent : prochaines gardes, confirmations, disponibilités --------------------------------------


def _agent(tableau, agent, garde):
    from kazern.planning.models import Confirmation
    from kazern.planning.selectors import gardes_de_l_agent

    maintenant = timezone.now()
    confirmations = Confirmation.objects.filter(
        agent=agent, etat=Confirmation.Etat.ATTENTE, debut__gt=maintenant
    ).select_related("creneau__modele", "engin", "poste")
    if confirmations:
        tableau.blocs.append(
            Bloc(
                "Présences à confirmer",
                "coche",
                [
                    Ligne(
                        _quand(c.debut),
                        " · ".join(
                            str(x) for x in (c.creneau.modele.libelle, c.engin, c.poste and c.poste.libelle) if x
                        ),
                        _url("planning:confirmation", c.pk),
                        "attente",
                        "À confirmer",
                    )
                    for c in confirmations
                ],
            )
        )
    prochaines = [
        g
        for g in gardes_de_l_agent(agent, maintenant, maintenant + timedelta(days=45))
        if garde is None or g.pk != garde.pk
    ][:5]
    tableau.blocs.append(
        Bloc(
            "Mes prochaines gardes",
            "calendrier",
            [
                Ligne(
                    _quand(g.debut),
                    " · ".join(str(x) for x in (g.creneau.modele.libelle, g.engin, g.poste and g.poste.libelle) if x),
                    _url("planning:mes_gardes"),
                )
                for g in prochaines
            ],
            vide="Aucune garde prévue dans les 45 prochains jours.",
            lien=_url("planning:disponibilites"),
            lien_libelle="Saisir mes disponibilités",
        )
    )
    # Obligations à traiter : visite médicale, FMPA, recyclages, permis (les plus urgentes).
    from kazern.personnel import espace

    ctx = tableau.contextes.get(agent.id)
    obligations = espace.obligations(agent, ctx=ctx, regles=tableau.regles if ctx else None)
    urgentes = [o for o in obligations if o.etat != espace.EN_COURS][:5]
    tableau.blocs.append(
        Bloc(
            "Mes obligations",
            "horloge",
            [
                Ligne(o.libelle, o.detail, _url("personnel:mes_obligations"), o.classe_etat, o.libelle_etat)
                for o in urgentes
            ],
            vide="Visite médicale, FMPA, recyclages et permis : tout est à jour.",
            lien=_url("personnel:mes_obligations"),
            lien_libelle="Toutes mes obligations",
        )
    )


# --- Assemblage -----------------------------------------------------------------------------------


def construire(request) -> TableauDeBord:
    from kazern.personnel.models import Agent

    utilisateur = request.user
    directs = roles_directs(utilisateur)
    agent = Agent.objects.filter(utilisateur=utilisateur).first()
    # Le chef de centre pilote : pas de geste de terrain sur son accueil, même s'il est de garde (P6.1).
    chef_de_centre = Role.CHEF_CENTRE in directs
    pilote = pilote_le_centre(utilisateur)
    garde = None if chef_de_centre else garde_en_cours(agent)

    if garde is not None:
        poste = garde.poste.libelle if garde.poste else "De garde"
        tableau = TableauDeBord(
            profil=poste,
            sous_titre=" · ".join(
                str(x) for x in (garde.engin, garde.creneau.planning.cis.nom, f"garde {garde.creneau.modele.code}") if x
            ),
        )
        _blocs_de_garde(tableau, garde, agent, utilisateur)
    else:
        principal = next((r for r in ORDRE_PROFILS if r in directs), None)
        tableau = TableauDeBord(profil=Role(principal).label if principal else "Agent")
        if agent is not None and not (directs - {Role.AGENT}):
            tableau.sous_titre = "Pas de garde en ce moment"

    if chef_de_centre:
        cis = _cis_de_travail(request, [Role.CHEF_CENTRE])
        if cis is not None:
            _chef_de_centre(tableau, cis, utilisateur)
    elif Role.CHEF_GARDE in directs:
        cis = _cis_de_travail(request, [Role.CHEF_GARDE])
        if cis is not None:
            _chef_de_garde(tableau, cis)
    if Role.REFERENT_MATERIEL in directs:
        cis = _cis_de_travail(request, [Role.REFERENT_MATERIEL])
        if cis is not None:
            _referent_materiel(tableau, cis)
    if Role.GESTIONNAIRE_RH in directs:
        _echeances(tableau, utilisateur, [Role.GESTIONNAIRE_RH])
    elif Role.REFERENT_APTITUDE in directs:
        cis = _cis_de_travail(request, [Role.REFERENT_APTITUDE])
        if cis is not None:
            _referent_aptitude(tableau, cis)
    if directs & {Role.CHEF_GARDE, Role.GESTIONNAIRE_RH} and not chef_de_centre:
        tableau.tuiles.append(
            Tuile("Statistiques", "statistiques", "Voir", "ok", "Effectifs, activité, taux", _url("statistiques:index"))
        )
    if agent is not None:
        tableau.agent = agent
        if not pilote:  # ni gardes, ni disponibilités, ni obligations personnelles sur le poste de pilotage
            _agent(tableau, agent, garde)
    return tableau


ORDRE_PROFILS = (
    Role.ADMINISTRATEUR,
    Role.CHEF_CENTRE,
    Role.CHEF_GARDE,
    Role.REFERENT_MATERIEL,
    Role.GESTIONNAIRE_RH,
    Role.REFERENT_APTITUDE,
    Role.REFERENT_FORMATION,
    Role.CHEF_AGRES,
    Role.ENCADREMENT,
    Role.SUPPORT,
    Role.AGENT,
)
