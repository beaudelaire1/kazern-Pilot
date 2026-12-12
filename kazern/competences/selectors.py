"""Préchargement des données d'éligibilité (quelques requêtes pour tout un lot d'agents)."""

from collections import defaultdict
from datetime import datetime

from kazern.personnel.models import Absence, Agent, Aptitude, Titre

from .eligibilite import (
    CompetenceDetenue,
    ContexteAgent,
    DecisionAptitude,
    Exigence,
    Indisponibilite,
    RegleCompetence,
    Verdict,
    evaluer,
)
from .models import Competence, CompetenceAgent, SeanceMaintien


def charger_regles(sdis_id: int) -> dict[int, RegleCompetence]:
    regles = {}
    competences = Competence.objects.filter(sdis_id=sdis_id).prefetch_related("prerequis", "titres_requis")
    for c in competences:
        regles[c.id] = RegleCompetence(
            id=c.id,
            libelle=c.libelle,
            duree_validite_mois=c.duree_validite_mois,
            fmpa_heures=c.fmpa_heures,
            fmpa_periode_mois=c.fmpa_periode_mois,
            prerequis=tuple(p.id for p in c.prerequis.all()),
            titres_requis=tuple(t.id for t in c.titres_requis.all()),
            noms_titres=tuple((t.id, t.libelle) for t in c.titres_requis.all()),
        )
    return regles


def charger_contextes(
    agent_ids, debut: datetime | None = None, fin: datetime | None = None
) -> dict[int, ContexteAgent]:
    agent_ids = list(agent_ids)
    contextes = {
        a.id: ContexteAgent(agent_id=a.id, nom=a.nom_complet, actif=a.actif, date_sortie=a.date_sortie)
        for a in Agent.objects.filter(id__in=agent_ids)
    }
    for apt in Aptitude.objects.filter(agent_id__in=agent_ids):
        contextes[apt.agent_id].aptitudes.append(
            DecisionAptitude(
                statut=apt.statut,
                decide_le=apt.decide_le,
                valide_jusqu_au=apt.valide_jusqu_au,
                fonctions_interdites=tuple(apt.fonctions_interdites or ()),
            )
        )
    for ca in CompetenceAgent.objects.filter(agent_id__in=agent_ids):
        contextes[ca.agent_id].competences[ca.competence_id] = CompetenceDetenue(
            competence_id=ca.competence_id,
            obtenue_le=ca.obtenue_le,
            derniere_validation=ca.derniere_validation,
            suspendue=ca.suspendue,
        )
    for titre in Titre.objects.filter(agent_id__in=agent_ids).select_related("type"):
        ctx = contextes[titre.agent_id]
        ctx.titres[titre.type_id] = titre.valide_jusqu_au
        ctx.libelles_titres[titre.type_id] = titre.type.libelle
    seances = defaultdict(set)
    for seance_id, competence_id in SeanceMaintien.competences.through.objects.filter(
        seancemaintien__agent_id__in=agent_ids
    ).values_list("seancemaintien_id", "competence_id"):
        seances[seance_id].add(competence_id)
    for seance in SeanceMaintien.objects.filter(agent_id__in=agent_ids):
        contextes[seance.agent_id].seances.append((seance.date, seance.heures, frozenset(seances[seance.id])))
    absences = Absence.objects.filter(agent_id__in=agent_ids).select_related("motif")
    if debut and fin:
        absences = absences.filter(debut__lt=fin, fin__gt=debut)
    for absence in absences:
        contextes[absence.agent_id].indisponibilites.append(
            Indisponibilite(absence.debut, absence.fin, f"absence ({absence.motif.libelle.lower()})")
        )
    _seances_de_formation(contextes, agent_ids, debut, fin)
    return contextes


def _seances_de_formation(contextes, agent_ids, debut, fin) -> None:
    """Une séance de formation où l'agent est inscrit le rend indisponible au planning (spec 3.3).

    Une seule requête : une ligne par (séance, inscrit), la jointure du filtre servant aussi à la projection.
    """
    from kazern.rh.models import Inscription, SeanceFormation, SessionFormation

    seances = SeanceFormation.objects.filter(
        session__inscriptions__agent_id__in=agent_ids,
        session__inscriptions__presence__in=[Inscription.Presence.INSCRIT, Inscription.Presence.PRESENT],
    ).exclude(session__etat=SessionFormation.Etat.ANNULEE)
    if debut and fin:
        seances = seances.filter(debut__lt=fin, fin__gt=debut)
    for agent_id, d, f, intitule in seances.values_list(
        "session__inscriptions__agent_id", "debut", "fin", "session__intitule"
    ):
        contextes[agent_id].indisponibilites.append(Indisponibilite(d, f, f"formation ({intitule})"))


def evaluer_agent(agent: Agent, exigence: Exigence, debut: datetime, fin: datetime) -> Verdict:
    regles = charger_regles(agent.sdis_id)
    return evaluer(charger_contextes([agent.id], debut, fin)[agent.id], exigence, debut, fin, regles)


def evaluer_lot(agents, exigence: Exigence, debut: datetime, fin: datetime) -> dict[int, Verdict]:
    agents = list(agents)
    if not agents:
        return {}
    regles = charger_regles(agents[0].sdis_id)
    contextes = charger_contextes([a.id for a in agents], debut, fin)
    return {a.id: evaluer(contextes[a.id], exigence, debut, fin, regles) for a in agents}
