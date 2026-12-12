from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import services
from .forms import FormulaireChangementImpose, FormulaireCodeTOTP, FormulaireConnexion, FormulaireMotDePasse
from .middleware import CLE_2FA
from .models import AppareilTOTP, Invitation
from .perimetre import exige_double_authentification


class Connexion(auth_views.LoginView):
    template_name = "comptes/connexion.html"
    authentication_form = FormulaireConnexion
    redirect_authenticated_user = True


class Deconnexion(auth_views.LogoutView):
    pass


def _suivant(request, defaut="/"):
    suivant = request.POST.get("next") or request.GET.get("next") or defaut
    if not url_has_allowed_host_and_scheme(suivant, {request.get_host()}, request.is_secure()):
        return defaut
    return suivant


@login_required
def double_authentification(request):
    """Vérifie le code TOTP, ou enrôle l'appareil si aucun n'est encore confirmé."""
    appareil = AppareilTOTP.objects.filter(utilisateur=request.user).first()
    enrolement = appareil is None or not appareil.est_actif
    if enrolement:
        appareil = services.preparer_totp(request.user) if request.method == "GET" or appareil is None else appareil
    formulaire = FormulaireCodeTOTP(request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        if services.verifier_totp(appareil, formulaire.cleaned_data["code"]):
            request.session[CLE_2FA] = True
            request.session.cycle_key()
            if enrolement:
                messages.success(request, "Double authentification activée.")
            return redirect(_suivant(request))
        formulaire.add_error("code", "Code incorrect ou déjà utilisé. Saisissez le code affiché maintenant.")
    return render(
        request,
        "comptes/double_authentification.html",
        {
            "formulaire": formulaire,
            "enrolement": enrolement,
            "qr": services.qr_svg(appareil) if enrolement else "",
            "secret": appareil.secret if enrolement else "",
            "lien_application": services.uri_totp(appareil) if enrolement else "",
            "obligatoire": exige_double_authentification(request.user),
            "next": _suivant(request),
        },
    )


@login_required
def securite(request):
    appareil = AppareilTOTP.objects.filter(utilisateur=request.user, confirme_le__isnull=False).first()
    return render(
        request,
        "comptes/securite.html",
        {
            "sessions": request.user.sessions_actives.all(),
            "cle_courante": request.session.session_key,
            "totp_actif": appareil is not None,
            "totp_obligatoire": exige_double_authentification(request.user),
        },
    )


@login_required
@require_POST
def revoquer_session(request, pk):
    services.revoquer_session(request.user, pk)
    if request.headers.get("HX-Request"):
        return HttpResponse("")
    messages.success(request, "Appareil déconnecté.")
    return redirect("comptes:securite")


@login_required
@require_POST
def activer_totp(request):
    AppareilTOTP.objects.filter(utilisateur=request.user, confirme_le__isnull=True).delete()
    request.session.pop(CLE_2FA, None)
    return redirect("comptes:double_authentification")


def invitation(request, jeton):
    invitation = Invitation.valide_pour(jeton)
    if invitation is None:
        # Spec 21.12 : lien expiré ou rejoué → page neutre, sans aucune donnée.
        return render(request, "comptes/lien_invalide.html", status=410)
    formulaire = FormulaireMotDePasse(invitation.utilisateur, request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        utilisateur = services.accepter_invitation(invitation, formulaire.cleaned_data["mot_de_passe"])
        login(request, utilisateur, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Compte activé. Bienvenue !")
        return redirect("core:accueil")
    return render(request, "comptes/invitation.html", {"formulaire": formulaire, "utilisateur": invitation.utilisateur})


@login_required
def changer_mot_de_passe(request):
    """Changement imposé à la première connexion d'un compte créé avec un mot de passe provisoire."""
    from django.contrib.auth import update_session_auth_hash

    from kazern.audit.models import EvenementAudit
    from kazern.audit.services import journaliser

    utilisateur = request.user
    if not utilisateur.doit_changer_mot_de_passe:
        return redirect("core:accueil")
    formulaire = FormulaireChangementImpose(utilisateur, request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        utilisateur.set_password(formulaire.cleaned_data["mot_de_passe"])
        utilisateur.doit_changer_mot_de_passe = False
        utilisateur.save(update_fields=["password", "doit_changer_mot_de_passe"])
        update_session_auth_hash(request, utilisateur)
        journaliser(
            EvenementAudit.Action.MODIFICATION, acteur=utilisateur, objet=utilisateur, apres={"mot_de_passe": "changé"}
        )
        messages.success(request, "Mot de passe enregistré. Bienvenue !")
        return redirect("core:accueil")
    return render(request, "comptes/changer_mot_de_passe.html", {"formulaire": formulaire})
