"""Règles des documents du centre : qui rédige, qui lit, numérotation, diffusion, accusé de lecture."""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles, utilisateurs_du_cis

from .models import Charte, Compteur, Destinataire, DocumentCIS
from .nettoyage import est_vide, nettoyer
from .types import TYPES

Action = EvenementAudit.Action

# Voient et gèrent tous les documents de leur centre, brouillons compris.
ROLES_GESTION = (Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
# Règlent la charte (logos, coordonnées, couleur) dans le Paramétrage.
ROLES_CHARTE = (Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
ROLES_REDACTION = tuple({r for t in TYPES.values() for r in t.redacteurs})


# --- Droits ---------------------------------------------------------------------------------------


def types_redigeables(utilisateur, cis) -> list:
    return [t for t in TYPES.values() if a_role(utilisateur, t.redacteurs, cis.pk)]


def peut_rediger(utilisateur, type_cle: str, cis) -> bool:
    definition = TYPES.get(type_cle)
    return definition is not None and a_role(utilisateur, definition.redacteurs, cis.pk)


def peut_gerer(utilisateur, document: DocumentCIS) -> bool:
    """Modifier le brouillon, diffuser, suivre les lectures, archiver."""
    if not getattr(utilisateur, "is_authenticated", False):
        return False
    if document.auteur_id == utilisateur.id and a_role(utilisateur, document.definition.redacteurs, document.cis_id):
        return True
    if a_role(utilisateur, ROLES_GESTION, document.cis_id):
        return True
    return Role.GESTIONNAIRE_RH in document.definition.redacteurs and a_role(
        utilisateur, (Role.GESTIONNAIRE_RH,), document.cis_id
    )


def membre_du_cis(utilisateur, cis_id: int) -> bool:
    """Agent affecté au centre aujourd'hui (compte sapeur sans habilitation comprise)."""
    agent = getattr(utilisateur, "agent", None)
    if agent is None:
        return False
    jour = timezone.localdate()
    return agent.affectations.filter(Q(fin__isnull=True) | Q(fin__gte=jour), cis_id=cis_id, debut__lte=jour).exists()


def peut_lire(utilisateur, document: DocumentCIS) -> bool:
    if peut_gerer(utilisateur, document):
        return True
    if document.etat == DocumentCIS.Etat.BROUILLON:
        return False
    if document.destinataires.filter(utilisateur=utilisateur).exists():
        return True
    roles = set(document.roles_lecteurs or ())
    if not roles or document.definition.confidentiel:
        return False
    if a_role(utilisateur, roles, document.cis_id):
        return True
    return Role.AGENT in roles and membre_du_cis(utilisateur, document.cis_id)


def documents_lisibles(utilisateur, cis, *, limite: int = 300) -> list[DocumentCIS]:
    """Documents diffusés ou archivés du centre que l'utilisateur peut lire, les plus récents d'abord."""
    candidats = (
        DocumentCIS.objects.filter(cis=cis)
        .exclude(etat=DocumentCIS.Etat.BROUILLON)
        .select_related("cis", "agent_concerne")
        .order_by("-date_document", "-cree_le")[:limite]
    )
    return [d for d in candidats if peut_lire(utilisateur, d)]


def brouillons(utilisateur, cis) -> list[DocumentCIS]:
    candidats = DocumentCIS.objects.filter(cis=cis, etat=DocumentCIS.Etat.BROUILLON).select_related("cis", "auteur")
    return [d for d in candidats if peut_gerer(utilisateur, d)]


def a_lire(utilisateur):
    return (
        Destinataire.objects.filter(
            utilisateur=utilisateur, lu_le__isnull=True, document__etat=DocumentCIS.Etat.DIFFUSE
        )
        .select_related("document__cis")
        .order_by("-document__diffuse_le")
    )


def centres_documents(utilisateur) -> set[int]:
    """Centres où l'utilisateur a quelque chose à voir : habilitations, affectation, documents reçus."""
    ids = cis_accessibles(utilisateur)
    agent = getattr(utilisateur, "agent", None)
    if agent is not None:
        ids |= set(agent.affectations.values_list("cis_id", flat=True))
    ids |= set(Destinataire.objects.filter(utilisateur=utilisateur).values_list("document__cis_id", flat=True))
    return ids


# --- Personnes du centre --------------------------------------------------------------------------


def personnes_du_cis(cis, *, elargi: bool = False) -> list:
    """Comptes actifs du centre : agents qui y sont affectés et habilitations posées sur le centre.

    `elargi` ajoute les comptes habilités sur le groupement ou tout le SDIS (RH, SSSM, administrateur),
    qu'on peut choisir un par un sans qu'ils fassent partie du « personnel du centre »."""
    from django.contrib.auth import get_user_model

    from kazern.comptes.models import Habilitation
    from kazern.personnel.models import Agent

    jour = timezone.localdate()
    if elargi:
        ids = {u.pk for u in utilisateurs_du_cis(cis, [r.value for r in Role])}
    else:
        ids = set(
            Habilitation.objects.filter(Q(fin__isnull=True) | Q(fin__gte=jour), cis=cis, debut__lte=jour).values_list(
                "utilisateur_id", flat=True
            )
        )
    ids |= set(
        Agent.objects.filter(
            Q(affectations__fin__isnull=True) | Q(affectations__fin__gte=jour),
            affectations__cis=cis,
            affectations__debut__lte=jour,
            utilisateur__isnull=False,
        ).values_list("utilisateur_id", flat=True)
    )
    return list(
        get_user_model()
        .objects.filter(pk__in=ids, is_active=True)
        .select_related("agent__grade")
        .order_by("last_name", "first_name", "username")
    )


def nom_affiche(utilisateur) -> str:
    agent = getattr(utilisateur, "agent", None)
    if agent is not None:
        grade = f"{agent.grade} " if agent.grade_id else ""
        return f"{grade}{agent.nom.upper()} {agent.prenom}"
    return utilisateur.get_full_name() or utilisateur.username


GROUPES = (
    ("tous", "Tout le personnel du centre", None),
    ("chefs_agres", "Chefs d'agrès, de garde et de centre", Role.CHEF_AGRES),
    ("chefs_garde", "Chefs de garde et de centre", Role.CHEF_GARDE),
    ("chef_centre", "Chef de centre et adjoints", Role.CHEF_CENTRE),
)


def membres_du_groupe(cis, cle: str) -> set[int]:
    for code, _libelle, role in GROUPES:
        if code == cle:
            if role is None:
                return {p.pk for p in personnes_du_cis(cis)}
            return {u.pk for u in utilisateurs_du_cis(cis, [role])}
    return set()


# --- Rédaction ------------------------------------------------------------------------------------


def instantane(document: DocumentCIS) -> dict:
    return {
        "type": document.type,
        "reference": document.reference,
        "objet": document.objet,
        "date": document.date_document.isoformat() if document.date_document else None,
        "etat": document.etat,
        "champs": document.champs,
        "roles_lecteurs": document.roles_lecteurs,
        "agent_concerne": document.agent_concerne_id,
        "signataire": document.signataire,
    }


def enregistrer_brouillon(document: DocumentCIS, par) -> DocumentCIS:
    if document.pk and document.etat != DocumentCIS.Etat.BROUILLON:
        raise ValidationError("Un document diffusé ne se modifie plus.")
    document.corps = nettoyer(document.corps)
    if est_vide(document.corps):
        raise ValidationError("Le texte du document est vide.")
    if document.definition.confidentiel:
        document.roles_lecteurs = []
    avant = None
    if document.pk:
        ancien = DocumentCIS.objects.get(pk=document.pk)
        avant = instantane(ancien)
    else:
        document.auteur = par
    document.full_clean(exclude=["auteur"])
    with transaction.atomic():
        document.save()
        journaliser(
            Action.MODIFICATION if avant else Action.CREATION,
            acteur=par,
            objet=document,
            avant=avant,
            apres=instantane(document),
        )
    return document


def numeroter(document: DocumentCIS) -> str:
    """Numéro suivant du type pour l'année du document : CODE-PRÉFIXE-AAAA-NNN. À appeler en transaction."""
    annee = document.date_document.year
    compteur, _ = Compteur.objects.get_or_create(cis=document.cis, type=document.type, annee=annee)
    compteur = Compteur.objects.select_for_update().get(pk=compteur.pk)
    compteur.dernier += 1
    compteur.save(update_fields=["dernier"])
    return f"{document.cis.code}-{document.definition.prefixe}-{annee}-{compteur.dernier:03d}"


def diffuser(document: DocumentCIS, destinataires, par) -> DocumentCIS:
    """Numérote, fige et adresse le document. Chaque destinataire est prévenu et doit en accuser la lecture."""
    from kazern.notifications.services import notifier

    if document.etat != DocumentCIS.Etat.BROUILLON:
        raise ValidationError("Ce document a déjà été diffusé.")
    destinataires = {u.pk: u for u in destinataires if u is not None and u.is_active}
    concerne = document.agent_concerne.utilisateur if document.agent_concerne_id else None
    if concerne is not None and concerne.is_active:
        destinataires[concerne.pk] = concerne
    if not destinataires and not document.roles_lecteurs:
        raise ValidationError("Choisissez au moins un destinataire, ou des rôles qui liront le document.")
    with transaction.atomic():
        document = DocumentCIS.objects.select_for_update().select_related("cis").get(pk=document.pk)
        if document.etat != DocumentCIS.Etat.BROUILLON:
            raise ValidationError("Ce document a déjà été diffusé.")
        avant = instantane(document)
        document.reference = numeroter(document)
        document.etat = DocumentCIS.Etat.DIFFUSE
        document.diffuse_le = timezone.now()
        document.save(update_fields=["reference", "etat", "diffuse_le", "modifie_le"])
        Destinataire.objects.bulk_create(
            [Destinataire(document=document, utilisateur=u) for u in destinataires.values()]
        )
        journaliser(
            Action.MODIFICATION,
            acteur=par,
            objet=document,
            avant=avant,
            apres=instantane(document) | {"destinataires": sorted(destinataires)},
        )
    notifier(
        [u for u in destinataires.values() if u.pk != par.pk],
        f"{document.get_type_display()} {document.reference}",
        f"{document.objet} — à lire, puis confirmez votre lecture.",
        categorie="documents",
        lien=reverse("documents:document", args=[document.uid]),
        cis=document.cis,
    )
    return document


def accuser_lecture(document: DocumentCIS, utilisateur) -> bool:
    if document.etat == DocumentCIS.Etat.BROUILLON:
        return False
    nombre = Destinataire.objects.filter(document=document, utilisateur=utilisateur, lu_le__isnull=True).update(
        lu_le=timezone.now()
    )
    if nombre:
        journaliser(Action.MODIFICATION, acteur=utilisateur, objet=document, apres={"lecture": "confirmée"})
    return bool(nombre)


def relancer(document: DocumentCIS, par) -> int:
    from kazern.notifications.services import notifier

    retardataires = [
        d.utilisateur for d in document.destinataires.filter(lu_le__isnull=True).select_related("utilisateur")
    ]
    notifier(
        retardataires,
        f"Rappel : {document.get_type_display()} {document.reference}",
        f"{document.objet} — votre accusé de lecture est attendu.",
        categorie="documents",
        lien=reverse("documents:document", args=[document.uid]),
        cis=document.cis,
    )
    journaliser(Action.MODIFICATION, acteur=par, objet=document, apres={"relance": len(retardataires)})
    return len(retardataires)


def archiver(document: DocumentCIS, par) -> None:
    if document.etat != DocumentCIS.Etat.DIFFUSE:
        raise ValidationError("Seul un document diffusé s'archive.")
    avant = instantane(document)
    document.etat = DocumentCIS.Etat.ARCHIVE
    document.save(update_fields=["etat", "modifie_le"])
    journaliser(Action.MODIFICATION, acteur=par, objet=document, avant=avant, apres=instantane(document))


def supprimer_brouillon(document: DocumentCIS, par) -> None:
    if document.etat != DocumentCIS.Etat.BROUILLON:
        raise ValidationError("Un document diffusé ne se supprime pas : archivez-le.")
    journaliser(Action.SUPPRESSION, acteur=par, objet=document, avant=instantane(document))
    document.delete()


# --- Charte du centre -----------------------------------------------------------------------------

LOGO_POIDS_MAX = 2 * 1024 * 1024
LOGO_COTE_MAX = 600  # pixels : net à l'impression sur 25 mm, léger en base
Image.MAX_IMAGE_PIXELS = 40_000_000


def charte_de(cis) -> Charte:
    """La charte enregistrée, sinon une charte par défaut non enregistrée (aucun logo)."""
    return Charte.objects.filter(cis=cis).first() or Charte(
        cis=cis, intitule=f"Service départemental d'incendie et de secours — {cis.groupement.sdis.nom}"
    )


def preparer_logo(fichier) -> bytes:
    """Logo PNG ou JPEG → PNG d'au plus LOGO_COTE_MAX pixels, transparence conservée, sans métadonnées."""
    if fichier.size > LOGO_POIDS_MAX:
        raise ValidationError("Logo trop lourd : 2 Mo au plus.")
    try:
        image = Image.open(fichier)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Ce fichier n'est pas une image lisible.") from exc
    if image.format not in {"PNG", "JPEG"}:
        raise ValidationError("Formats acceptés pour un logo : PNG ou JPEG.")
    image = image.convert("RGBA")
    image.thumbnail((LOGO_COTE_MAX, LOGO_COTE_MAX), Image.Resampling.LANCZOS)
    propre = Image.frombytes("RGBA", image.size, image.tobytes())
    sortie = BytesIO()
    propre.save(sortie, "PNG", optimize=True)
    return sortie.getvalue()
