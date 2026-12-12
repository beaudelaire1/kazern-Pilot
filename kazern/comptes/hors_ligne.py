"""Partition du stockage hors ligne par compte (T40, RF-13, ADR-13).

Le serveur annonce sur chaque page HTML à quel compte elle appartient, et le centre affiché. Le
service worker (templates/pwa/sw.js) ne garde que les pages du compte annoncé : une page d'un autre
compte, ou une page anonyme (connexion), efface celles du précédent. Au retour du réseau, une saisie
porte le compte qui l'a signée ; `verifications.views.synchro` refuse celle d'un autre compte.
"""

ENTETE_COMPTE = "X-Kazern-Compte"
ENTETE_CENTRE = "X-Kazern-Centre"
ANONYME = "anonyme"


def compte_de(utilisateur) -> str:
    """Identifiant public (jamais l'id séquentiel) du compte, ou « anonyme »."""
    if utilisateur is None or not utilisateur.is_authenticated:
        return ANONYME
    return str(utilisateur.uid)


class PartitionHorsLigneMiddleware:
    """Annonce le compte et le centre des pages HTML, et interdit leur conservation hors du service worker."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        if reponse.get("Content-Type", "").startswith("text/html"):
            compte = compte_de(getattr(request, "user", None))
            reponse[ENTETE_COMPTE] = compte
            centre = getattr(request, "centre_choisi", None)
            if centre is not None:
                reponse[ENTETE_CENTRE] = str(centre)
            if compte != ANONYME:
                # Après déconnexion, « Précédent » ne doit pas rouvrir une page du compte sortant.
                reponse.setdefault("Cache-Control", "private, no-store")
        return reponse
