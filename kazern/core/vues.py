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


def _cis_par_defaut(agent) -> int | None:
    """Le centre où l'agent est de garde en ce moment, sinon son affectation principale."""
    if agent is None:
        return None
    from django.utils import timezone

    from kazern.planning.models import AffectationGarde

    maintenant = timezone.now()
    garde = (
        AffectationGarde.objects.filter(
            agent=agent, creneau__debut__lte=maintenant, creneau__fin__gt=maintenant, creneau__planning__etat="publie"
        )
        .values_list("creneau__planning__cis_id", flat=True)
        .first()
    )
    if garde:
        return garde
    return agent.affectations.order_by("-principale", "-debut").values_list("cis_id", flat=True).first()


def choisir_cis(request, roles=None):
    """CIS choisi dans le périmètre : paramètre, sinon mémorisé en session, sinon celui de l'agent
    (de garde, sinon affectation principale), sinon le premier."""
    from kazern.organisation.models import CIS
    from kazern.personnel.models import Agent

    ids = cis_accessibles(request.user, roles)
    agent = Agent.objects.filter(utilisateur=request.user).first()
    if roles is None and agent:
        ids |= set(agent.affectations.values_list("cis_id", flat=True))
    centres = list(CIS.objects.filter(pk__in=ids).select_related("groupement").order_by("nom"))
    if not centres:
        refuser(request, "aucun centre dans le périmètre")
    voulu = request.GET.get("cis") or request.POST.get("cis") or request.session.get("kp_cis") or _cis_par_defaut(agent)
    choisi = next((c for c in centres if str(c.pk) == str(voulu)), centres[0])
    request.session["kp_cis"] = choisi.pk
    return choisi, centres


def exiger(request, roles, cis_id, objet=None):
    if not a_role(request.user, roles, cis_id):
        refuser(request, "rôle insuffisant pour ce centre", objet)


def rediriger_suivant(request, defaut):
    """Redirige vers `suivant` (POST ou GET) s'il reste sur le site, sinon vers `defaut` (nom d'URL ou chemin)."""
    from django.shortcuts import redirect
    from django.utils.http import url_has_allowed_host_and_scheme

    suivant = request.POST.get("suivant") or request.GET.get("suivant")
    if suivant and url_has_allowed_host_and_scheme(suivant, {request.get_host()}, request.is_secure()):
        return redirect(suivant)
    return redirect(defaut)
