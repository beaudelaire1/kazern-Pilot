"""Intergiciels transverses : sonde de santé, identifiant de corrélation, CSP."""

import contextvars
import logging
import uuid

from django.db import connection
from django.http import JsonResponse

_id_requete: contextvars.ContextVar[str] = contextvars.ContextVar("id_requete", default="-")

CHEMIN_SANTE = "/sante/"

# CSP stricte (spec 17.2) : aucune ressource tierce, aucun script ni style en ligne.
POLITIQUE_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


def id_requete_courant() -> str:
    return _id_requete.get()


class SondeSanteMiddleware:
    """Répond à `/sante/` avant le contrôle d'hôte et la redirection HTTPS.

    Docker et Coolify interrogent le conteneur en HTTP via `localhost` ; ces appels
    ne doivent pas dépendre de `ALLOWED_HOSTS`. La réponse ne contient aucune donnée.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path != CHEMIN_SANTE:
            return self.get_response(request)
        try:
            with connection.cursor() as curseur:
                curseur.execute("SELECT 1")
        except Exception:  # noqa: BLE001 — la sonde doit répondre quoi qu'il arrive
            logging.getLogger(__name__).exception("Sonde de santé : base de données injoignable")
            return JsonResponse({"statut": "indisponible"}, status=503)
        return JsonResponse({"statut": "ok"})


class IdentifiantRequeteMiddleware:
    """Attribue un identifiant de corrélation à chaque requête (spec 21.12)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        entrant = request.headers.get("X-Request-ID", "")
        identifiant = entrant if entrant.isalnum() and len(entrant) <= 64 else uuid.uuid4().hex[:16]
        request.id_requete = identifiant
        jeton = _id_requete.set(identifiant)
        try:
            response = self.get_response(request)
        finally:
            _id_requete.reset(jeton)
        response["X-Request-ID"] = identifiant
        return response


class PolitiqueSecuriteContenuMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", POLITIQUE_CSP)
        response.setdefault("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
        # Application authentifiée : aucune page, même publique (connexion, invitation), n'est à indexer.
        response.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response


class FiltreIdentifiantRequete(logging.Filter):
    def filter(self, record):
        record.id_requete = id_requete_courant()
        return True
