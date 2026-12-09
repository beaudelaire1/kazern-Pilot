"""Rapports RH : mêmes données en Excel (cadre d'export de kazern.echanges) et en PDF.

Chaque rapport suit la signature des exports : (cis_ids, sdis, mois) -> (en-têtes, lignes).
"""

from collections import Counter

from kazern.echanges.exports import Export


def _centres(cis_ids):
    from kazern.organisation.models import CIS

    return list(CIS.objects.filter(pk__in=cis_ids).select_related("groupement__sdis"))


def _agents(cis_ids):
    from kazern.personnel.selectors import agents_du_cis

    return list(agents_du_cis(cis_ids).filter(actif=True).order_by("nom", "prenom"))


def effectifs(cis_ids, sdis, mois):
    from kazern.personnel.models import Statut

    agents = _agents(cis_ids)
    statuts = [s for s in Statut if any(a.statut == s for a in agents)]
    compte = Counter((a.grade, a.statut) for a in agents)
    grades = sorted({a.grade for a in agents}, key=lambda g: (g is None, g.ordre if g else 0, str(g)))
    entetes = ["Grade", *[s.label for s in statuts], "Total"]
    lignes = []
    for grade in grades:
        valeurs = [compte[(grade, s.value)] for s in statuts]
        lignes.append([grade.libelle if grade else "Sans grade", *valeurs, sum(valeurs)])
    lignes.append(["Total", *[sum(1 for a in agents if a.statut == s) for s in statuts], len(agents)])
    return entetes, lignes


def visites(cis_ids, sdis, mois):
    from . import visites as module

    entetes = [
        "Matricule",
        "Nom",
        "Prénom",
        "Décision",
        "Décidée le",
        "Valable jusqu'au",
        "Échéance",
        "Situation",
        "Rendez-vous prévu",
    ]
    lignes = [
        [
            s.agent.matricule,
            s.agent.nom.upper(),
            s.agent.prenom,
            s.decision,
            s.decide_le,
            s.valide_jusqu_au,
            s.echeance,
            s.libelle,
            s.planifiee.rendez_vous.strftime("%d/%m/%Y %H:%M") if s.planifiee else "",
        ]
        for s in module.suivi(_agents(cis_ids))
    ]
    return entetes, lignes


def formations(cis_ids, sdis, mois):
    from . import formations as module

    entetes = ["Matricule", "Nom", "Prénom", "En retard", "Sessions manquées", "Postes qu'il ne peut plus tenir"]
    lignes = []
    for cis in _centres(cis_ids):
        for i in module.incomplets(_agents([cis.pk]), cis):
            lignes.append(
                [
                    i.agent.matricule,
                    i.agent.nom.upper(),
                    i.agent.prenom,
                    " ; ".join(f"{o.libelle} ({o.detail})" for o in i.manques),
                    " ; ".join(f"{s.intitule} du {s.debut:%d/%m/%Y}" for s in i.absences),
                    " ; ".join(p for p, _ in i.postes_perdus),
                ]
            )
    return entetes, lignes


def habillement(cis_ids, sdis, mois):
    from . import habillement as module

    entetes = ["Matricule", "Nom", "Prénom", "État", "Manque", "Tailles à renseigner"]
    lignes = [
        [
            e.agent.matricule,
            e.agent.nom.upper(),
            e.agent.prenom,
            "Complet" if e.complet else "Incomplet",
            " ; ".join(f"{q} × {a.libelle}{f' ({t})' if t else ''}" for a, q, t in e.manques),
            ", ".join(e.tailles_manquantes),
        ]
        for e in module.etats(_agents(cis_ids), sdis)
    ]
    return entetes, lignes


def aptitudes(cis_ids, sdis, mois):
    from kazern.echanges.exports import aptitudes as exporter

    return exporter(cis_ids, sdis, mois)


RAPPORTS = {
    r.cle: r
    for r in (
        Export("effectifs", "Effectifs par grade et statut", "Agents en effectif, grade par grade.", effectifs),
        Export(
            "aptitudes",
            "Aptitudes",
            "Décision d'aptitude et dates, sans aucun détail médical.",
            aptitudes,
            sensible=True,
        ),
        Export("visites", "Visites médicales", "Échéances des visites et rendez-vous prévus.", visites, sensible=True),
        Export(
            "formations",
            "Formations en retard",
            "Recyclages et FMPA en retard, sessions manquées, postes perdus.",
            formations,
        ),
        Export("habillement", "Habillement", "État de la dotation de chaque agent et ce qui manque.", habillement),
    )
}
