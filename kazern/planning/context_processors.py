"""Onglets du module planning selon les rôles (affichage seulement : chaque vue revérifie)."""

from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role


def onglets(request):
    resolution = getattr(request, "resolver_match", None)
    if not resolution or resolution.namespace != "planning" or not request.user.is_authenticated:
        return {}
    return {
        "onglets_cadre": a_role(request.user, (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)),
        "onglets_planif": a_role(request.user, (Role.CHEF_CENTRE, Role.ADMINISTRATEUR)),
    }
