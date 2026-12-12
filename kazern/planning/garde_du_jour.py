"""Garde du jour modifiée par le chef de garde (RF-35, demande du porteur du 12/12/2026).

Le chef de garde ajoute un agent, le retire ou le déclare présent mais indisponible (occupé à la
caserne ou autre motif), pour la garde en cours ou commençant aujourd'hui. Les contrôles
d'éligibilité et de chevauchement sont ceux de la planification (`services.affecter`) : rien n'est
contourné, seul le périmètre dans le temps change.

Réserve à valider (design § 8.5, V-RF35) : un agent retiré en cours de garde perd son affectation (le
journal garde l'heure et le motif) ; le décompte des heures déjà faites (activité SPV, P9.4) reste à
arbitrer par le centre. La contrainte « un agent par poste et par créneau » n'est pas modifiée.
"""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role

from . import services
from .models import AffectationGarde, Creneau, IndisponibiliteGarde, Planning

ROLES_PLANIFICATION = (Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
ROLES_GARDE_DU_JOUR = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)


def est_du_jour(creneau: Creneau, maintenant=None) -> bool:
    """Garde en cours, ou qui commence aujourd'hui (heure locale), et pas encore terminée."""
    maintenant = maintenant or timezone.now()
    if creneau.fin <= maintenant or creneau.planning.etat == Planning.Etat.VERROUILLE:
        return False
    return creneau.debut <= maintenant or timezone.localtime(creneau.debut).date() == timezone.localdate(maintenant)


def peut_modifier(utilisateur, creneau: Creneau) -> bool:
    """Planificateur (chef de centre, administrateur) sur tout créneau ; chef de garde sur la garde du jour."""
    cis_id = creneau.planning.cis_id
    if a_role(utilisateur, ROLES_PLANIFICATION, cis_id):
        return True
    return (
        a_role(utilisateur, ROLES_GARDE_DU_JOUR, cis_id)
        and creneau.planning.etat != Planning.Etat.BROUILLON
        and est_du_jour(creneau)
    )


def peut_declarer(utilisateur, creneau: Creneau) -> bool:
    """Indisponibilité en garde : seulement pendant la garde du jour, par les rôles de la garde du jour."""
    return a_role(utilisateur, ROLES_GARDE_DU_JOUR, creneau.planning.cis_id) and est_du_jour(creneau)


@transaction.atomic
def ajouter(creneau, engin, poste, agent, acteur, justification: str = "", remplace=None) -> AffectationGarde:
    """Mêmes contrôles que la planification ; une garde commencée compte pour l'agent à partir de maintenant."""
    affectation = services.affecter(creneau, engin, poste, agent, acteur, justification, remplace=remplace)
    maintenant = timezone.now()
    if creneau.debut < maintenant < affectation.fin and affectation.debut < maintenant:
        affectation.debut = maintenant
        affectation.save(update_fields=["debut"])
    return affectation


@transaction.atomic
def retirer(affectation: AffectationGarde, acteur, motif: str) -> None:
    """Retrait avec motif. Pendant la garde, l'heure du retrait est conservée au journal (réserve V-RF35)."""
    motif = (motif or "").strip()
    en_cours = affectation.debut <= timezone.now() < affectation.fin
    if en_cours and not motif:
        raise services.ErreurBloquante("motif du retrait obligatoire pendant la garde")
    services.retirer(affectation, acteur, f"{motif} (retiré en cours de garde)" if en_cours else motif)


@transaction.atomic
def declarer_indisponible(affectation: AffectationGarde, par, motif: str, precision: str = "") -> IndisponibiliteGarde:
    if not est_du_jour(affectation.creneau):
        raise ValidationError("Seule la garde du jour peut être modifiée.")
    if motif not in IndisponibiliteGarde.Motif.values:
        raise ValidationError("Motif inconnu.")
    if affectation.indisponibilites.filter(fin__isnull=True).exists():
        raise ValidationError("Cet agent est déjà indiqué indisponible.")
    maintenant = timezone.now()
    indispo = IndisponibiliteGarde.objects.create(
        affectation=affectation,
        debut=max(maintenant, affectation.debut),
        motif=motif,
        precision=precision.strip()[:150],
        declaree_par=par,
    )
    journaliser(
        EvenementAudit.Action.CREATION,
        acteur=par,
        objet=indispo,
        apres={"agent": affectation.agent_id, "motif": motif, "precision": indispo.precision},
    )
    return indispo


@transaction.atomic
def lever_indisponibilite(affectation: AffectationGarde, par) -> IndisponibiliteGarde | None:
    indispo = affectation.indisponibilites.filter(fin__isnull=True).first()
    if indispo is None:
        return None
    indispo.fin = max(timezone.now(), indispo.debut + timedelta(seconds=1))
    indispo.levee_par = par
    indispo.save(update_fields=["fin", "levee_par"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=par, objet=indispo, apres={"fin": indispo.fin.isoformat()})
    return indispo


def indisponibilites_en_cours(affectations) -> dict[int, IndisponibiliteGarde]:
    """{affectation_id: indisponibilité ouverte} en une requête."""
    ids = [a.pk for a in affectations]
    if not ids:
        return {}
    return {i.affectation_id: i for i in IndisponibiliteGarde.objects.filter(affectation_id__in=ids, fin__isnull=True)}
