"""Contrôle rôle + périmètre côté serveur (spec 1.3, 17.2).

Toutes les vues et tous les sélecteurs passent par ces fonctions : un utilisateur ne lit
ni n'écrit jamais hors des CIS couverts par ses habilitations en cours de validité.
"""

from collections.abc import Iterable

from django.db.models import Q
from django.utils import timezone

from .models import INCLUSIONS, ROLES_DOUBLE_AUTHENTIFICATION, Habilitation, Role


def _compte_actif(utilisateur) -> bool:
    return bool(getattr(utilisateur, "is_authenticated", False) and utilisateur.is_active)


def _habilitations(utilisateur):
    if not _compte_actif(utilisateur):
        return Habilitation.objects.none()
    jour = timezone.localdate()
    # Mémoïsation limitée à l'objet utilisateur, donc à la requête : `request.user` est rechargé
    # à chaque requête, une révocation s'applique dès la suivante (ADR-12). Clé datée : une
    # habilitation qui expire à minuit n'est pas resservie le lendemain par un objet de longue durée.
    return _memo(utilisateur, jour)[0]


def _memo(utilisateur, jour):
    """(habilitations du jour, CIS accessibles déjà calculés par jeu de rôles) — portés par l'objet utilisateur."""
    cache = getattr(utilisateur, "_cache_habilitations", None)
    if cache is None or cache[0] != jour:
        habilitations = list(
            Habilitation.objects.filter(utilisateur=utilisateur, debut__lte=jour)
            .filter(Q(fin__isnull=True) | Q(fin__gte=jour))
            .filter(Q(cis__isnull=True) | Q(cis__actif=True, cis__groupement__actif=True))
            .filter(Q(groupement__isnull=True) | Q(groupement__actif=True))
            .select_related("groupement", "cis__groupement")
        )
        cache = (jour, (habilitations, {}))
        utilisateur._cache_habilitations = cache
    return cache[1]


def roles_effectifs(utilisateur) -> set[str]:
    roles = set()
    for habilitation in _habilitations(utilisateur):
        roles.add(habilitation.role)
        roles |= set(INCLUSIONS.get(habilitation.role, ()))
    if _compte_actif(utilisateur) and getattr(utilisateur, "is_superuser", False):
        roles.add(Role.ADMINISTRATEUR)
    return roles


def roles_directs(utilisateur) -> set[str]:
    """Rôles accordés tels quels, sans ceux qu'ils incluent : ils disent le profil de l'utilisateur."""
    roles = {h.role for h in _habilitations(utilisateur)}
    if _compte_actif(utilisateur) and getattr(utilisateur, "is_superuser", False):
        roles.add(Role.ADMINISTRATEUR)
    return roles


def pilote_le_centre(utilisateur) -> bool:
    """Chef de centre ou adjoint : il pilote et ne fait aucun geste de terrain, même de garde.

    L'administrateur fonctionnel garde ses écrans d'administration.
    """
    directs = roles_directs(utilisateur)
    return Role.CHEF_CENTRE in directs and Role.ADMINISTRATEUR not in directs


def acces_verifications(utilisateur) -> bool:
    """Le chef de centre n'accède pas aux vérifications, sauf s'il est aussi référent matériel."""
    return not pilote_le_centre(utilisateur) or Role.REFERENT_MATERIEL in roles_directs(utilisateur)


def cis_accessibles(utilisateur, roles: Iterable[str] | None = None) -> set[int]:
    """Identifiants des CIS où l'utilisateur détient au moins un des `roles` (tous si None)."""
    if not _compte_actif(utilisateur):
        return set()
    roles = frozenset(roles) if roles is not None else None
    deja = _memo(utilisateur, timezone.localdate())[1]
    if roles not in deja:
        deja[roles] = _calculer_cis_accessibles(utilisateur, roles)
    return set(deja[roles])


def _calculer_cis_accessibles(utilisateur, roles: frozenset[str] | None) -> set[int]:
    from kazern.organisation.models import CIS

    actifs = CIS.objects.filter(actif=True, groupement__actif=True)
    if getattr(utilisateur, "is_superuser", False) and (roles is None or Role.ADMINISTRATEUR in roles):
        return set(actifs.values_list("id", flat=True))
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
    return set(actifs.filter(pk__in=cis_ids).values_list("pk", flat=True))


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


def utilisateurs_du_cis(cis, roles: Iterable[str]) -> list:
    """Utilisateurs actifs détenant un des `roles` sur ce CIS (directement, par groupement ou SDIS)."""
    if not cis.actif or not cis.groupement.actif:
        return []
    jour = timezone.localdate()
    roles = set(roles)
    englobants = {r for r, inclus in INCLUSIONS.items() if set(inclus) & roles} | roles
    habilitations = (
        Habilitation.objects.filter(role__in=englobants, debut__lte=jour, utilisateur__is_active=True)
        .filter(Q(fin__isnull=True) | Q(fin__gte=jour))
        .filter(Q(cis=cis) | Q(groupement_id=cis.groupement_id) | Q(sdis_id=cis.groupement.sdis_id))
        .select_related("utilisateur")
        .order_by("utilisateur_id")
    )
    vus, resultat = set(), []
    for habilitation in habilitations:
        if habilitation.utilisateur_id not in vus:
            vus.add(habilitation.utilisateur_id)
            resultat.append(habilitation.utilisateur)
    return resultat
