from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser

from .models import Habilitation, SessionActive
from .perimetre import oublier_cache


def _appareil(request) -> str:
    agent = request.headers.get("User-Agent", "")
    for nom in ("Edg", "Firefox", "Chrome", "Safari"):
        if nom in agent:
            navigateur = {"Edg": "Edge"}.get(nom, nom)
            break
    else:
        navigateur = "Navigateur"
    for nom in ("Android", "iPhone", "iPad", "Windows", "Mac OS", "Linux"):
        if nom in agent:
            return f"{navigateur} — {nom}"
    return navigateur


@receiver(user_logged_in)
def enregistrer_session(sender, request, user, **kwargs):
    if request is None:
        return
    if not request.session.session_key:
        request.session.save()
    SessionActive.objects.update_or_create(
        cle_session=request.session.session_key, defaults={"utilisateur": user, "appareil": _appareil(request)}
    )
    journaliser(EvenementAudit.Action.CONNEXION, acteur=user, objet=user)


@receiver(user_logged_out)
def oublier_session(sender, request, user, **kwargs):
    if request is not None and request.session.session_key:
        SessionActive.objects.filter(cle_session=request.session.session_key).delete()


@receiver(post_save, sender=Habilitation)
@receiver(post_delete, sender=Habilitation)
def invalider_habilitations(sender, instance, **kwargs):
    """Un objet utilisateur déjà chargé ne resert pas des habilitations modifiées (ADR-12)."""
    utilisateur = instance._state.fields_cache.get("utilisateur")
    if utilisateur is not None:
        oublier_cache(utilisateur)
