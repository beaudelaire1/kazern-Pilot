from datetime import timedelta

from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .models import SessionActive
from .perimetre import exige_double_authentification

CLE_2FA = "kp_2fa"
PREFIXES_LIBRES = ("/static/", "/media/", "/sante/", "/sw.js", "/manifest.webmanifest", "/hors-ligne/", "/c/")


class DoubleAuthentificationMiddleware:
    """Impose la seconde étape TOTP aux comptes qui l'ont activée ou dont le rôle l'exige (spec 1.2)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        utilisateur = request.user
        if utilisateur.is_authenticated and not request.session.get(CLE_2FA):
            libres = (*PREFIXES_LIBRES, reverse("comptes:double_authentification"), reverse("comptes:deconnexion"))
            if not request.path.startswith(libres):
                appareil = getattr(utilisateur, "totp", None)
                if (appareil and appareil.est_actif) or exige_double_authentification(utilisateur):
                    return redirect(f"{reverse('comptes:double_authentification')}?next={request.get_full_path()}")
        return self.get_response(request)


class ChangementMotDePasseMiddleware:
    """Mot de passe provisoire (compte importé) : rien d'autre n'est accessible avant de le changer."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        utilisateur = request.user
        if utilisateur.is_authenticated and getattr(utilisateur, "doit_changer_mot_de_passe", False):
            libres = (*PREFIXES_LIBRES, reverse("comptes:changer_mot_de_passe"), reverse("comptes:deconnexion"))
            if not request.path.startswith(libres):
                return redirect("comptes:changer_mot_de_passe")
        return self.get_response(request)


class SuiviSessionMiddleware:
    """Met à jour « vu le » des appareils connectés, au plus toutes les 5 minutes."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        if request.user.is_authenticated and request.session.session_key:
            seuil = timezone.now() - timedelta(minutes=5)
            SessionActive.objects.filter(cle_session=request.session.session_key, vu_le__lt=seuil).update(
                vu_le=timezone.now()
            )
        return reponse
