"""Dossier numérique du sapeur : identité, carrière, pièces classées par type avec leur validité.

Les pièces restent les documents chiffrés de kazern.personnel. Chaque consultation du dossier et
chaque ouverture d'une pièce est journalisée. Accès : RH et chef de centre du centre de l'agent,
et l'agent lui-même pour ses propres pièces.
"""

from datetime import timedelta

from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.personnel import selectors
from kazern.personnel.models import Document, TypeDocument

VALIDE, BIENTOT, EXPIRE, PERMANENT = "valide", "bientot", "expire", "permanent"
LIBELLES_VALIDITE = {
    VALIDE: ("Valide", "ok"),
    BIENTOT: ("Expire bientôt", "attente"),
    EXPIRE: ("Expiré", "alerte"),
    PERMANENT: ("Sans échéance", "inactif"),
}
HORIZON = timedelta(days=60)


def peut_consulter(utilisateur, agent) -> bool:
    return agent.utilisateur_id == utilisateur.id or selectors.peut_gerer(utilisateur, agent)


def validite(document: Document, jour=None) -> str:
    jour = jour or timezone.localdate()
    if document.echeance is None:
        return PERMANENT
    if document.echeance < jour:
        return EXPIRE
    return BIENTOT if document.echeance <= jour + HORIZON else VALIDE


def classer(agent) -> list[dict]:
    """Pièces regroupées par type, dans l'ordre des types, avec leur validité."""
    jour = timezone.localdate()
    pieces = list(agent.documents.defer("contenu_chiffre").order_by("-date_document", "-depose_le"))
    sections = []
    for valeur, libelle in TypeDocument.choices:
        documents = [d for d in pieces if d.type == valeur]
        if documents:
            sections.append(
                {
                    "type": valeur,
                    "libelle": libelle,
                    "documents": [{"document": d, "validite": LIBELLES_VALIDITE[validite(d, jour)]} for d in documents],
                }
            )
    return sections


def journaliser_consultation(utilisateur, agent) -> None:
    if agent.utilisateur_id != utilisateur.id:
        journaliser(EvenementAudit.Action.CONSULTATION, acteur=utilisateur, objet=agent, apres={"dossier": True})


def documents_expires(agents, jour=None) -> list[Document]:
    """Pièces expirées et non remplacées : la plus récente de chaque type, par agent, est échue."""
    jour = jour or timezone.localdate()
    dernieres = {}
    for document in (
        Document.objects.filter(agent__in=list(agents))
        .defer("contenu_chiffre")
        .select_related("agent")
        .order_by("agent_id", "type", "-date_document", "-depose_le")
    ):
        dernieres.setdefault((document.agent_id, document.type), document)
    return sorted(
        (d for d in dernieres.values() if d.echeance and d.echeance < jour), key=lambda d: (d.echeance, d.agent.nom)
    )
