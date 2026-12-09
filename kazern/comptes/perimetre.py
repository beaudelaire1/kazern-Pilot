"""Contrôle rôle + périmètre côté serveur (spec 1.3, 17.2).

Toutes les vues et tous les sélecteurs passent par ces fonctions : un utilisateur ne lit
ni n'écrit jamais hors des CIS couverts par ses habilitations en cours de validité.
"""

from collections.abc import Iterable

from django.db.models import Q
from django.utils import timezone

from .models import INCLUSIONS, ROLES_DOUBLE_AUTHENTIFICATION, Habilitation, Role


def _habilitations(utilisateur):
    if not getattr(utilisateur, "is_authenticated", False) or not utilisateur.is_active:
        return Habilitation.objects.none()
    if not hasattr(utilisateur, "_cache_habilitations"):
        jour = timezone.localdate()
        utilisateur._cache_habilitations = list(
            Habilitation.objects.filter(utilisateur=utilisateur, debut__lte=jour)
            .filter(Q(fin__isnull=True) | Q(fin__gte=jour))
            .select_related("groupement", "cis__groupement")
        )
    return utilisateur._cache_habilitations


def roles_effectifs(utilisateur) -> set[str]:
    roles = set()
    for habilitation in _habilitations(utilisateur):
        roles.add(habilitation.role)
        roles |= set(INCLUSIONS.get(habilitation.role, ()))
    if getattr(utilisateur, "is_superuser", False):
        roles.add(Role.ADMINISTRATEUR)
    return roles


def cis_accessibles(utilisateur, roles: Iterable[str] | None = None) -> set[int]:
    """Identifiants des CIS où l'utilisateur détient au moins un des `roles` (tous si None)."""
    from kazern.organisation.models import CIS

    roles = set(roles) if roles else None
    if getattr(utilisateur, "is_superuser", False) and (roles is None or Role.ADMINISTRATEUR in roles):
        return set(CIS.objects.values_list("id", flat=True))
    sdis_ids, groupement_ids, cis_ids = set(), set(), set()
    for habilitation in _habilitations(utilisateur):
        couverts = {habilitation.role} | set(INCLUSIONS.get(habilitation.role, ()))
        if roles is not None and not (couverts & roles):
            continue
        if habilitation.cis_id:
            cis_ids.add(habilitation.cis_id)
        elif habilitation.groupement_id:
            groupement_ids.add(habilitation.groupement_id)
        elif habilitation.sdis_id:
            sdis_ids.add(habilitation.sdis_id)
    if groupement_ids or sdis_ids:
        cis_ids |= set(
            CIS.objects.filter(Q(groupement_id__in=groupement_ids) | Q(groupement__sdis_id__in=sdis_ids)).values_list(
                "id", flat=True
            )
        )
    return cis_ids


def a_role(utilisateur, roles: Iterable[str], cis_id: int | None = None) -> bool:
    roles = set(roles)
    if cis_id is None:
        return bool(roles_effectifs(utilisateur) & roles)
    return cis_id in cis_accessibles(utilisateur, roles)


def exige_double_authentification(utilisateur) -> bool:
    return bool(roles_effectifs(utilisateur) & ROLES_DOUBLE_AUTHENTIFICATION)


def oublier_cache(utilisateur) -> None:
    if hasattr(utilisateur, "_cache_habilitations"):
        del utilisateur._cache_habilitations
