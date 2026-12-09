"""Briques de vues : contrôle rôle + périmètre systématique (spec 1.3, 21.2 : vues fines)."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.perimetre import a_role, cis_accessibles


def refuser(request, motif: str = "", objet=None):
    """Refus 403 journalisé (spec 22.2 : tentative hors périmètre journalisée)."""
    journaliser(
        EvenementAudit.Action.REFUS, acteur=request.user, objet=objet, apres={"chemin": request.path, "motif": motif}
    )
    raise PermissionDenied(motif)


class AccesRoleMixin(LoginRequiredMixin):
    """Exige au moins un des `roles`. `cis_ids` donne le périmètre utilisable par la vue."""

    roles: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if self.roles and not a_role(request.user, self.roles):
            refuser(request, "rôle insuffisant")
        return super().dispatch(request, *args, **kwargs)

    @property
    def cis_ids(self) -> set[int]:
        if not hasattr(self, "_cis_ids"):
            self._cis_ids = cis_accessibles(self.request.user, self.roles or None)
        return self._cis_ids

    def verifier_cis(self, cis_id: int, objet=None):
        if cis_id not in self.cis_ids:
            refuser(self.request, "hors périmètre", objet)
