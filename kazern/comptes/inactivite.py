"""Déconnexion automatique après une période d'inactivité (P10.4).

Côté serveur, la session retient l'instant de la dernière requête de l'utilisateur ; au-delà de
`KAZERN_INACTIVITE_MINUTES` (20 par défaut) sans activité, la requête suivante ferme la session et
renvoie à la connexion. Côté navigateur (static/js/session.js), un avertissement s'affiche 60 s
avant l'échéance ; l'activité (clavier, souris, toucher, requêtes htmx) prolonge par un appel léger.
"""

import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

CLE = "kp_activite"
LIBRES = ("/static/", "/media/", "/sante/", "/sw.js", "/manifest.webmanifest", "/hors-ligne/")


def limite_secondes() -> int:
    return max(1, int(getattr(settings, "KAZERN_INACTIVITE_MINUTES", 20))) * 60


class InactiviteMiddleware:
    """Ferme la session restée inactive plus longtemps que la limite ; sinon note l'activité."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not request.path.startswith(LIBRES):
            maintenant = int(time.time())
            derniere = request.session.get(CLE)
            if derniere is not None and maintenant - derniere > limite_secondes():
                logout(request)
                messages.info(
                    request,
                    f"Session fermée après {limite_secondes() // 60} minutes d'inactivité : reconnectez-vous.",
                )
                connexion = f"{reverse('comptes:connexion')}?next={request.get_full_path()}"
                if request.headers.get("HX-Request"):
                    reponse = HttpResponse(status=204)
                    reponse["HX-Redirect"] = connexion
                    return reponse
                if request.path == reverse("comptes:prolonger"):
                    return JsonResponse({"connecte": False, "connexion": connexion}, status=401)
                return redirect(connexion)
            # Écrire au plus une fois toutes les 30 s : pas d'écriture de session à chaque requête.
            if derniere is None or maintenant - derniere >= 30:
                request.session[CLE] = maintenant
        return self.get_response(request)


@require_POST
def prolonger(request):
    """Appel du navigateur quand l'utilisateur est actif : l'intergiciel a déjà noté l'activité."""
    if not request.user.is_authenticated:
        return JsonResponse({"connecte": False, "connexion": reverse("comptes:connexion")}, status=401)
    request.session[CLE] = int(time.time())
    return JsonResponse({"connecte": True, "restant": limite_secondes()})
