"""Tableau de bord RH : tout ce qui attend une action, en un écran."""

from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from kazern.personnel.models import Engagement
from kazern.personnel.selectors import agents_du_cis

from . import dossier, formations, habillement, visites
from .models import DemandeTenue, SessionFormation

HORIZON_ENGAGEMENT = 90


@dataclass
class Synthese:
    visites_echues: list
    visites_proches: list
    incomplets: list
    tenues_incompletes: list
    demandes: list
    documents_expires: list
    engagements: list
    sessions: list


def agents_du_centre(cis):
    return list(agents_du_cis([cis.pk]).filter(actif=True).order_by("nom", "prenom"))


def engagements_a_echeance(agents, jour=None, horizon=HORIZON_ENGAGEMENT) -> list[dict]:
    """Dernier engagement SPV de chaque agent, quand il se termine dans l'horizon (ou est terminé)."""
    jour = jour or timezone.localdate()
    derniers = {}
    for engagement in Engagement.objects.filter(agent__in=agents).order_by("agent_id", "-fin"):
        derniers.setdefault(engagement.agent_id, engagement)
    par_id = {a.id: a for a in agents}
    lignes = [
        {"agent": par_id[e.agent_id], "fin": e.fin, "jours": (e.fin - jour).days}
        for e in derniers.values()
        if e.fin <= jour + timedelta(days=horizon)
    ]
    return sorted(lignes, key=lambda x: x["fin"])


def synthese(cis) -> Synthese:
    agents = agents_du_centre(cis)
    suivi = visites.suivi(agents)
    return Synthese(
        visites_echues=[s for s in suivi if s.categorie == visites.ECHUE],
        visites_proches=[s for s in suivi if s.categorie in (visites.SOUS_30, visites.SOUS_60)],
        incomplets=formations.incomplets(agents, cis),
        tenues_incompletes=[e for e in habillement.etats(agents, cis.groupement.sdis) if not e.complet],
        demandes=list(
            DemandeTenue.objects.filter(cis=cis, etat__in=habillement.EN_ATTENTE)
            .select_related("agent", "article")
            .order_by("cree_le")
        ),
        documents_expires=dossier.documents_expires(agents),
        engagements=engagements_a_echeance(agents),
        sessions=list(
            SessionFormation.objects.filter(cis=cis, etat=SessionFormation.Etat.PREVUE, fin__gte=timezone.now())
            .select_related("competence")
            .order_by("debut")[:5]
        ),
    )
