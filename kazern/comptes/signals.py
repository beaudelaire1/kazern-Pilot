from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser

from .models import SessionActive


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
