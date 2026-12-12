"""Règles métier du personnel (spec 2)."""

import mimetypes

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.core.chiffrement import chiffrer_octets, dechiffrer_octets

from . import selectors
from .models import Agent, Aptitude, Document, StatutAptitude

TAILLE_MAX_DOCUMENT = 10 * 1024 * 1024
TYPES_DOCUMENTS = {"application/pdf", "image/jpeg", "image/png"}
# Signature des premiers octets : le type annoncé par le navigateur ne suffit pas.
SIGNATURES = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}


def instantane(agent: Agent) -> dict:
    """Vue auditée d'un agent : jamais les coordonnées en clair dans le journal (spec 18.3)."""
    return {
        "matricule": agent.matricule,
        "nom": agent.nom,
        "prenom": agent.prenom,
        "statut": agent.statut,
        "grade": agent.grade_id,
        "actif": agent.actif,
        "date_sortie": agent.date_sortie.isoformat() if agent.date_sortie else None,
    }


@transaction.atomic
def enregistrer_agent(agent: Agent, acteur, avant: dict | None = None) -> Agent:
    creation = agent.pk is None
    if not creation and not selectors.peut_gerer(acteur, agent):
        raise PermissionError("Gestion RH hors périmètre.")
    agent.full_clean()
    agent.save()
    journaliser(
        EvenementAudit.Action.CREATION if creation else EvenementAudit.Action.MODIFICATION,
        acteur=acteur,
        objet=agent,
        avant=avant,
        apres=instantane(agent),
    )
    return agent


@transaction.atomic
def saisir_aptitude(
    agent: Agent, acteur, *, statut, decide_le, valide_jusqu_au=None, prochaine_visite=None, fonctions_interdites=()
) -> Aptitude:
    """Saisie réservée au référent aptitude (spec 2.2). Restrictions = fonctions interdites, jamais un diagnostic."""
    if not selectors.peut_agir_sur_agent(acteur, agent, [Role.REFERENT_APTITUDE]):
        raise PermissionError("Seul le référent aptitude peut saisir une décision d'aptitude.")
    if statut not in StatutAptitude.values:
        raise ValidationError("Statut d'aptitude inconnu.")
    if statut != StatutAptitude.APTE_RESTRICTIONS and fonctions_interdites:
        raise ValidationError("Les fonctions interdites ne s'appliquent qu'au statut « apte avec restrictions ».")
    aptitude = Aptitude.objects.create(
        agent=agent,
        statut=statut,
        decide_le=decide_le,
        valide_jusqu_au=valide_jusqu_au,
        prochaine_visite=prochaine_visite,
        fonctions_interdites=list(fonctions_interdites),
        saisi_par=acteur,
    )
    journaliser(EvenementAudit.Action.CREATION, acteur=acteur, objet=aptitude, apres={"agent": agent.pk})
    return aptitude


def deposer_document(agent: Agent, acteur, fichier, *, type, titre, date_document=None, echeance=None) -> Document:
    if not selectors.peut_gerer(acteur, agent):
        raise PermissionError("Dépôt de document hors périmètre RH.")
    if fichier.size > TAILLE_MAX_DOCUMENT:
        raise ValidationError("Fichier trop lourd : 10 Mo au maximum.")
    type_mime = fichier.content_type or mimetypes.guess_type(fichier.name)[0] or ""
    if type_mime not in TYPES_DOCUMENTS:
        raise ValidationError("Format refusé : déposez un PDF, un JPEG ou un PNG.")
    contenu = fichier.read()
    if not contenu.startswith(SIGNATURES[type_mime]):
        raise ValidationError("Le contenu du fichier ne correspond pas à son format (PDF, JPEG ou PNG).")
    document = Document.objects.create(
        agent=agent,
        type=type,
        titre=titre,
        date_document=date_document,
        echeance=echeance,
        nom_fichier=fichier.name[:200],
        type_mime=type_mime,
        taille=len(contenu),
        contenu_chiffre=chiffrer_octets(contenu),
        depose_par=acteur,
    )
    journaliser(EvenementAudit.Action.CREATION, acteur=acteur, objet=document)
    return document


def lire_document(document: Document, acteur) -> bytes:
    agent = document.agent
    est_soi = selectors.peut_voir(acteur, agent, None) and agent.utilisateur_id == acteur.pk
    if not (selectors.peut_gerer(acteur, agent) or est_soi):
        raise PermissionError("Lecture de document hors périmètre.")
    journaliser(EvenementAudit.Action.CONSULTATION, acteur=acteur, objet=document)
    return dechiffrer_octets(bytes(document.contenu_chiffre))


def desactiver_sortants(a_la_date=None) -> int:
    """Désactivation automatique en fin d'engagement ou d'emploi (spec 1.2). Tâche quotidienne."""
    jour = a_la_date or timezone.localdate()
    sortants = Agent.objects.filter(actif=True, date_sortie__lt=jour)
    total = 0
    for agent in sortants.select_related("utilisateur"):
        agent.actif = False
        agent.save(update_fields=["actif"])
        if agent.utilisateur and agent.utilisateur.is_active:
            agent.utilisateur.is_active = False
            agent.utilisateur.save(update_fields=["is_active"])
            from kazern.comptes.services import revoquer_toutes_les_sessions

            revoquer_toutes_les_sessions(agent.utilisateur)
        journaliser(EvenementAudit.Action.MODIFICATION, objet=agent, apres={"desactivation_automatique": True})
        total += 1
    return total
