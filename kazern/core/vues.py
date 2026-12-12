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


def _cis_par_defaut(agent, cis_ids) -> int | None:
    """Centre autorisé de garde ou d'affectation principale en cours."""
    if agent is None:
        return None
    from django.db.models import Q
    from django.utils import timezone

    from kazern.planning.models import AffectationGarde

    maintenant = timezone.now()
    jour = timezone.localdate()
    affectations = agent.affectations.filter(cis_id__in=cis_ids, debut__lte=jour).filter(
        Q(fin__isnull=True) | Q(fin__gte=jour)
    )
    affectes = affectations.values_list("cis_id", flat=True)
    garde = (
        AffectationGarde.objects.filter(
            agent=agent,
            debut__lte=maintenant,
            fin__gt=maintenant,
            creneau__planning__etat="publie",
            creneau__planning__cis_id__in=affectes,
        )
        .order_by("debut", "pk")
        .values_list("creneau__planning__cis_id", flat=True)
        .first()
    )
    return garde or affectations.order_by("-principale", "-debut", "pk").values_list("cis_id", flat=True).first()


def choisir_cis(request, roles=None):
    """Sélection de contexte, jamais une délégation d'autorisation."""
    from kazern.organisation.selectors import cis_du_perimetre
    from kazern.personnel.models import Agent

    ids = cis_accessibles(request.user, roles)
    centres = list(cis_du_perimetre(ids).select_related("groupement").order_by("nom", "pk"))
    if not centres:
        refuser(request, "aucun centre dans le périmètre")
    par_id = {str(c.pk): c for c in centres}
    explicites = [source.get("cis") for source in (request.GET, request.POST) if "cis" in source]
    if explicites:
        if len(set(explicites)) != 1 or explicites[0] not in par_id:
            refuser(request, "centre explicite hors périmètre ou contradictoire")
        choisi = par_id[explicites[0]]
    else:
        memorise = request.session.get("kp_cis")
        choisi = par_id.get(str(memorise))
        if choisi is None:
            if request.method not in ("GET", "HEAD", "OPTIONS") and (memorise is not None or len(centres) > 1):
                refuser(request, "centre de travail à sélectionner de nouveau avant mutation")
            agent = Agent.objects.filter(utilisateur=request.user).first()
            choisi = par_id.get(str(_cis_par_defaut(agent, ids))) or centres[0]
    request.session["kp_cis"] = choisi.pk
    request.centre_choisi = choisi.pk  # annoncé au service worker (comptes.hors_ligne)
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
