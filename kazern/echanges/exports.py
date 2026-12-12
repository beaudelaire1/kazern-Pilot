"""Exports Excel : chaque export renvoie (titre, en-têtes, lignes) pour les centres autorisés."""

from dataclasses import dataclass
from datetime import date

from django.utils import timezone


@dataclass(frozen=True)
class Export:
    cle: str
    titre: str
    description: str
    produire: object  # (cis_ids, sdis, mois) -> (entetes, lignes)
    sensible: bool = False  # données de santé (décision d'aptitude) : accès journalisé à part
    par_mois: bool = False


def _agents(cis_ids):
    from kazern.personnel.selectors import agents_du_cis

    return agents_du_cis(cis_ids).prefetch_related("affectations__cis").select_related("utilisateur", "grade")


def _centre_principal(agent) -> str:
    affectation = next((a for a in agent.affectations.all() if a.principale and a.fin is None), None)
    return affectation.cis.code if affectation else ""


def personnel(cis_ids, sdis, mois, *, utilisateur=None):
    from kazern.personnel.selectors import annoter_droit_coordonnees

    entetes = [
        "Matricule",
        "Nom",
        "Prénom",
        "Statut",
        "Grade",
        "Caserne",
        "E-mail",
        "Téléphone",
        "Date d'entrée",
        "Fin prévue",
        "Identifiant",
        "En effectif",
    ]
    lignes = [
        [
            a.matricule,
            a.nom.upper(),
            a.prenom,
            a.get_statut_display(),
            a.grade.libelle if a.grade else "",
            _centre_principal(a),
            a.email_personnel if a.voir_coordonnees else "",
            a.telephone if a.voir_coordonnees else "",
            a.date_entree,
            a.date_sortie,
            a.utilisateur.username if a.utilisateur else "",
            "oui" if a.actif else "non",
        ]
        for a in annoter_droit_coordonnees(_agents(cis_ids), utilisateur).order_by("nom", "prenom")
    ]
    return entetes, lignes


def competences(cis_ids, sdis, mois):
    from kazern.personnel import espace

    entetes = [
        "Matricule",
        "Nom",
        "Prénom",
        "Code",
        "Compétence",
        "Obtenue le",
        "Dernière validation",
        "État",
        "Précision",
    ]
    lignes = []
    for agent in _agents(cis_ids).order_by("nom", "prenom"):
        for c in espace.competences(agent):
            lignes.append(
                [
                    agent.matricule,
                    agent.nom.upper(),
                    agent.prenom,
                    c["competence"].code,
                    c["competence"].libelle,
                    c["obtenue_le"],
                    c["derniere_validation"],
                    c["libelle_etat"],
                    c["precision"],
                ]
            )
    return entetes, lignes


def aptitudes(cis_ids, sdis, mois):
    from kazern.personnel.models import StatutAptitude
    from kazern.personnel.selectors import aptitude_courante

    entetes = ["Matricule", "Nom", "Prénom", "Décision", "Décidée le", "Valide jusqu'au", "Prochaine visite"]
    lignes = []
    for agent in _agents(cis_ids).order_by("nom", "prenom"):
        apt = aptitude_courante(agent)
        lignes.append(
            [
                agent.matricule,
                agent.nom.upper(),
                agent.prenom,
                StatutAptitude(apt.statut).label if apt else "Aucune décision",
                apt.decide_le if apt else None,
                apt.valide_jusqu_au if apt else None,
                apt.prochaine_visite if apt else None,
            ]
        )
    return entetes, lignes


def gardes(cis_ids, sdis, mois):
    from dateutil.relativedelta import relativedelta

    from kazern.planning.models import AffectationGarde

    debut = mois.replace(day=1)
    fin = debut + relativedelta(months=1)
    entetes = ["Début", "Fin", "Caserne", "Garde", "Engin", "Poste", "Matricule", "Agent", "Grade"]
    qs = (
        AffectationGarde.objects.filter(
            creneau__planning__cis_id__in=cis_ids, creneau__debut__gte=_instant(debut), creneau__debut__lt=_instant(fin)
        )
        .select_related("creneau__modele", "creneau__planning__cis", "engin", "poste", "agent__grade")
        .order_by("creneau__debut", "engin__ordre", "poste__ordre")
    )
    lignes = [
        [
            a.debut,
            a.fin,
            a.creneau.planning.cis.code,
            a.creneau.modele.libelle,
            a.engin.indicatif if a.engin else "",
            a.poste.libelle if a.poste else "Renfort",
            a.agent.matricule,
            f"{a.agent.nom.upper()} {a.agent.prenom}",
            a.agent.grade.code if a.agent.grade else "",
        ]
        for a in qs
    ]
    return entetes, lignes


def _instant(jour: date):
    from datetime import time

    from kazern.core.temps import instant_local

    return instant_local(jour, time.min)


def interventions(cis_ids, sdis, mois):
    from dateutil.relativedelta import relativedelta

    from kazern.registre.models import Intervention

    debut = mois.replace(day=1)
    fin = debut + relativedelta(months=1)
    entetes = ["N° Systel", "Caserne", "Nature", "Commune", "Adresse", "Alerte", "Départ", "Arrivée", "Fin", "Retour"]
    qs = (
        Intervention.objects.filter(cis_id__in=cis_ids, alerte__gte=_instant(debut), alerte__lt=_instant(fin))
        .select_related("cis")
        .order_by("alerte")
    )
    lignes = [
        [
            i.numero_systel,
            i.cis.code,
            i.get_nature_display(),
            i.commune,
            i.adresse,
            i.alerte,
            i.depart,
            i.arrivee,
            i.fin,
            i.retour,
        ]
        for i in qs
    ]
    return entetes, lignes


def stocks(cis_ids, sdis, mois):
    from kazern.materiel.models import Emplacement
    from kazern.materiel.services import etat_des_stocks

    entetes = [
        "Caserne",
        "Emplacement",
        "Code article",
        "Article",
        "Quantité",
        "Unité",
        "Seuil",
        "Sous le seuil",
        "Péremption la plus proche",
    ]
    emplacements = list(Emplacement.objects.filter(cis_id__in=cis_ids, actif=True).select_related("cis", "engin"))
    lignes = [
        [
            ligne.emplacement.cis.code,
            str(ligne.emplacement),
            ligne.article.code,
            ligne.article.libelle,
            ligne.quantite,
            ligne.article.unite,
            ligne.minimum,
            "oui" if ligne.sous_seuil else "non",
            ligne.peremption,
        ]
        for ligne in etat_des_stocks(emplacements)
    ]
    return entetes, lignes


EXPORTS = {
    e.cle: e
    for e in (
        Export("personnel", "Personnel", "Agents des centres, avec leur identifiant de connexion.", personnel),
        Export("competences", "Compétences", "Compétences détenues par agent, avec leur état du jour.", competences),
        Export(
            "aptitudes",
            "Aptitudes",
            "Décisions d'aptitude et prochaines visites (jamais de détail médical).",
            aptitudes,
            sensible=True,
        ),
        Export("gardes", "Gardes du mois", "Feuilles de garde du mois : qui tenait quel poste.", gardes, par_mois=True),
        Export(
            "interventions",
            "Registre des interventions",
            "Interventions du mois, avec leurs horaires.",
            interventions,
            par_mois=True,
        ),
        Export("stocks", "Stocks", "État des stocks par emplacement, seuils et péremptions.", stocks),
    )
}


def mois_demande(texte: str | None) -> date:
    aujourd_hui = timezone.localdate()
    try:
        annee, mois = (int(x) for x in (texte or "").split("-")[:2])
        return date(annee, mois, 1)
    except (TypeError, ValueError):
        return aujourd_hui.replace(day=1)


def _rapports_rh():
    """Rapports RH (kazern.rh.rapports) proposés aussi dans l'écran d'export."""
    from kazern.rh.rapports import RAPPORTS

    return {f"rh-{cle}": r for cle, r in RAPPORTS.items() if cle != "aptitudes"}


EXPORTS.update(_rapports_rh())
