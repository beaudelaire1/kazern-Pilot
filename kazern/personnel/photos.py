"""Photo d'identité du sapeur : préparation (recadrage, compression, EXIF retiré), droits, journal."""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role

from . import selectors
from .models import Agent, PhotoAgent

TAILLE_MAX = 8 * 1024 * 1024  # fichier envoyé ; le téléphone le réduit déjà avant l'envoi
COTE = 480  # pixels : net sur la fiche, léger dans l'annuaire
FORMATS = {"JPEG", "PNG"}
ROLES_PHOTO = (
    Role.CHEF_AGRES,
    Role.CHEF_GARDE,
    Role.CHEF_CENTRE,
    Role.GESTIONNAIRE_RH,
    Role.ADMINISTRATEUR,
)
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse les images piégées (bombes de décompression)


def preparer(fichier) -> bytes:
    """Image JPEG ou PNG → JPEG carré de COTE pixels, orientation corrigée, sans aucune métadonnée."""
    if fichier.size > TAILLE_MAX:
        raise ValidationError(f"Photo trop lourde ({fichier.size // 1_000_000} Mo) : 8 Mo au plus.")
    try:
        image = Image.open(fichier)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Ce fichier n'est pas une image lisible.") from exc
    if image.format not in FORMATS:
        raise ValidationError("Formats acceptés : JPEG ou PNG.")
    image = ImageOps.exif_transpose(image)  # le téléphone indique l'orientation dans l'EXIF
    image = ImageOps.fit(image.convert("RGB"), (COTE, COTE), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    sortie = BytesIO()
    # Une image neuve n'emporte ni EXIF, ni GPS, ni profil : seules les données de l'image.
    Image.frombytes("RGB", image.size, image.tobytes()).save(sortie, "JPEG", quality=85, optimize=True)
    return sortie.getvalue()


def peut_voir(utilisateur, agent: Agent) -> bool:
    """L'agent lui-même, ses chefs (agrès, garde, centre) dans leur périmètre, les RH, l'administrateur."""
    return agent.utilisateur_id == utilisateur.id or selectors.peut_voir(utilisateur, agent, ROLES_PHOTO)


def voit_des_photos(utilisateur) -> bool:
    """A-t-il un rôle qui donne à voir les photos (pour choisir photo ou initiales dans une liste) ?"""
    return a_role(utilisateur, ROLES_PHOTO)


def peut_changer(utilisateur, agent: Agent) -> bool:
    return agent.utilisateur_id == utilisateur.id or selectors.peut_gerer(utilisateur, agent)


@transaction.atomic
def enregistrer(agent: Agent, fichier, par) -> PhotoAgent:
    contenu = preparer(fichier)
    photo, _ = PhotoAgent.objects.update_or_create(agent=agent, defaults={"contenu": contenu})
    agent.photo_maj = timezone.now()
    agent.save(update_fields=["photo_maj"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=par, objet=agent, apres={"photo": "mise à jour"})
    return photo


@transaction.atomic
def retirer(agent: Agent, par) -> None:
    PhotoAgent.objects.filter(agent=agent).delete()
    agent.photo_maj = None
    agent.save(update_fields=["photo_maj"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=par, objet=agent, apres={"photo": "retirée"})
