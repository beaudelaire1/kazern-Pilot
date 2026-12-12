"""Règles des documents du centre : qui rédige, qui valide et signe, qui lit ; modèles et champs de fusion,
versions figées, numérotation, classement, recherche, pièces jointes, diffusion, accusé de lecture."""

import hashlib
import json
import zipfile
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
from kazern.core.chiffrement import chiffrer_octets, dechiffrer_octets

from . import fusion
from .models import (
    Charte,
    Classeur,
    Compteur,
    Destinataire,
    DocumentCIS,
    ModeleDocument,
    PieceJointe,
    VersionDocument,
    normaliser,
)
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


def peut_valider(utilisateur, document: DocumentCIS) -> bool:
    """Valider et signer : les valideurs du type, dans le centre du document (P7.2)."""
    return getattr(utilisateur, "is_authenticated", False) and a_role(
        utilisateur, document.definition.valideurs, document.cis_id
    )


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


def rechercher(qs, texte: str):
    """Chaque mot cherché doit figurer dans le texte indexé (sans accents ni casse)."""
    for mot in normaliser(texte).split():
        qs = qs.filter(texte_recherche__contains=mot)
    return qs


def documents_lisibles(
    utilisateur, cis, *, type_cle="", annee=None, classeur_id=None, recherche="", limite: int = 300
) -> list[DocumentCIS]:
    """Documents diffusés ou archivés du centre que l'utilisateur peut lire, les plus récents d'abord.

    Les filtres (type, année, classeur, mots) sont appliqués en base, avant la limite.
    """
    qs = DocumentCIS.objects.filter(cis=cis, etat__in=[DocumentCIS.Etat.DIFFUSE, DocumentCIS.Etat.ARCHIVE])
    if type_cle in TYPES:
        qs = qs.filter(type=type_cle)
    if annee:
        qs = qs.filter(date_document__year=annee)
    if classeur_id == "aucun":
        qs = qs.filter(classeur__isnull=True)
    elif classeur_id:
        qs = qs.filter(classeur_id=classeur_id)
    if recherche:
        qs = rechercher(qs, recherche)
    candidats = qs.select_related("cis", "agent_concerne", "classeur").order_by("-date_document", "-cree_le")[:limite]
    return [d for d in candidats if peut_lire(utilisateur, d)]


def annees_documents(cis) -> list[int]:
    return sorted(
        {
            d.year
            for d in DocumentCIS.objects.filter(
                cis=cis, etat__in=[DocumentCIS.Etat.DIFFUSE, DocumentCIS.Etat.ARCHIVE]
            ).dates("date_document", "year")
        },
        reverse=True,
    )


def brouillons(utilisateur, cis) -> list[DocumentCIS]:
    """Brouillons, documents en attente de validation et validés à diffuser, que l'utilisateur gère."""
    candidats = DocumentCIS.objects.filter(
        cis=cis, etat__in=[DocumentCIS.Etat.BROUILLON, DocumentCIS.Etat.SOUMIS, DocumentCIS.Etat.VALIDE]
    ).select_related("cis", "auteur")
    return [d for d in candidats if peut_gerer(utilisateur, d)]


def a_valider(utilisateur, cis) -> list[DocumentCIS]:
    candidats = DocumentCIS.objects.filter(cis=cis, etat=DocumentCIS.Etat.SOUMIS).select_related("cis", "auteur")
    return [d for d in candidats if peut_valider(utilisateur, d)]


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
        "classeur": document.classeur_id,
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
        raise ValidationError(
            "Un document soumis, signé ou diffusé ne se modifie plus. Retirez-le de la validation pour le reprendre."
            if document.etat == DocumentCIS.Etat.SOUMIS
            else "Un document signé ou diffusé ne se modifie plus."
        )
    document.corps = nettoyer(document.corps)
    if est_vide(document.corps):
        raise ValidationError("Le texte du document est vide.")
    if inconnus := fusion.inconnus(document.objet, document.corps):
        raise ValidationError(f"Champ de fusion inconnu : {', '.join(inconnus)}.")
    if document.classeur_id and document.classeur.cis_id != document.cis_id:
        raise ValidationError("Ce classeur appartient à un autre centre.")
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


# --- Circuit de validation et de signature (P7.2) -------------------------------------------------


def contenu_fige(document: DocumentCIS) -> dict:
    """Ce que la signature engage : texte, champs, signataire et empreinte de chaque pièce jointe."""
    return {
        "type": document.type,
        "reference": document.reference,
        "objet": document.objet,
        "date": document.date_document.isoformat() if document.date_document else None,
        "corps": document.corps,
        "champs": document.champs,
        "agent_concerne": document.agent_concerne_id,
        "signataire": document.signataire,
        "qualite_signataire": document.qualite_signataire,
        "pieces": [
            {"nom": p.nom_fichier, "empreinte": p.empreinte}
            for p in PieceJointe.objects.filter(document=document).order_by("deposee_le", "pk")
        ],
    }


def empreinte(contenu: dict) -> str:
    brut = json.dumps(contenu, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode()).hexdigest()


def _figer(document: DocumentCIS, evenement: str, par, commentaire: str = "") -> VersionDocument:
    contenu = contenu_fige(document)
    dernier = VersionDocument.objects.filter(document=document).order_by("-numero").values_list("numero", flat=True)
    return VersionDocument.objects.create(
        document=document,
        numero=(dernier.first() or 0) + 1,
        evenement=evenement,
        contenu=contenu,
        empreinte=empreinte(contenu),
        commentaire=commentaire,
        par=par,
    )


def version_signee(document: DocumentCIS) -> VersionDocument | None:
    return (
        VersionDocument.objects.filter(document=document, evenement=VersionDocument.Evenement.SIGNATURE)
        .order_by("-numero")
        .first()
    )


def integre(document: DocumentCIS) -> bool | None:
    """Vrai si le document est identique à sa version signée ; None s'il n'a pas été signé dans l'application."""
    signee = version_signee(document)
    return None if signee is None else empreinte(contenu_fige(document)) == signee.empreinte


def _verrouiller(document: DocumentCIS, etats) -> DocumentCIS:
    """Relit le document verrouillé et vérifie son état (deux validations simultanées : une seule passe)."""
    frais = (
        DocumentCIS.objects.select_for_update(of=("self",))
        .select_related("cis", "agent_concerne__grade")
        .get(pk=document.pk)
    )
    if frais.etat not in etats:
        raise ValidationError(f"Action impossible : le document est « {frais.get_etat_display().lower()} ».")
    return frais


def soumettre(document: DocumentCIS, par) -> DocumentCIS:
    """Le rédacteur soumet son brouillon : le texte est figé en version, les valideurs sont prévenus."""
    from kazern.notifications.services import notifier

    with transaction.atomic():
        document = _verrouiller(document, [DocumentCIS.Etat.BROUILLON])
        avant = instantane(document)
        document.etat = DocumentCIS.Etat.SOUMIS
        document.soumis_le = timezone.now()
        document.motif_rejet = ""
        document.save(update_fields=["etat", "soumis_le", "motif_rejet", "modifie_le"])
        version = _figer(document, VersionDocument.Evenement.SOUMISSION, par)
        journaliser(Action.MODIFICATION, acteur=par, objet=document, avant=avant, apres=instantane(document))
    valideurs = [u for u in utilisateurs_du_cis(document.cis, list(document.definition.valideurs)) if u.pk != par.pk]
    notifier(
        valideurs,
        f"{document.get_type_display()} à valider",
        f"{document.objet} — version {version.numero}, soumise par {nom_affiche(par)}.",
        categorie="documents",
        lien=reverse("documents:document", args=[document.uid]),
        cis=document.cis,
    )
    return document


def retirer(document: DocumentCIS, par) -> DocumentCIS:
    """L'auteur reprend un document soumis, avant toute décision : il redevient brouillon."""
    with transaction.atomic():
        document = _verrouiller(document, [DocumentCIS.Etat.SOUMIS])
        avant = instantane(document)
        document.etat = DocumentCIS.Etat.BROUILLON
        document.save(update_fields=["etat", "modifie_le"])
        journaliser(
            Action.MODIFICATION, acteur=par, objet=document, avant=avant, apres=instantane(document) | {"retire": True}
        )
    return document


def renvoyer(document: DocumentCIS, par, motif: str) -> DocumentCIS:
    """Le valideur renvoie le document à son auteur, avec un motif obligatoire."""
    from kazern.notifications.services import notifier

    motif = (motif or "").strip()
    if not motif:
        raise ValidationError("Indiquez le motif du renvoi : l'auteur doit savoir quoi reprendre.")
    with transaction.atomic():
        document = _verrouiller(document, [DocumentCIS.Etat.SOUMIS])
        if not peut_valider(par, document):
            raise PermissionError("Seul un valideur du document peut le renvoyer.")
        avant = instantane(document)
        document.etat = DocumentCIS.Etat.BROUILLON
        document.motif_rejet = motif
        document.save(update_fields=["etat", "motif_rejet", "modifie_le"])
        _figer(document, VersionDocument.Evenement.RENVOI, par, motif)
        journaliser(
            Action.MODIFICATION, acteur=par, objet=document, avant=avant, apres=instantane(document) | {"renvoi": motif}
        )
    notifier(
        [document.auteur] if document.auteur_id != par.pk else [],
        f"{document.get_type_display()} renvoyé",
        f"{document.objet} — {motif}",
        categorie="documents",
        lien=reverse("documents:document", args=[document.uid]),
        cis=document.cis,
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


def valider(document: DocumentCIS, par, *, qualite: str = "") -> DocumentCIS:
    """Valide et signe : champs de fusion figés, numéro attribué, signataire = le valideur, version signée.

    Le chef de centre (ou le RH pour ses actes) peut signer un brouillon qu'il gère sans le soumettre.
    """
    if not peut_valider(par, document):
        raise PermissionError("Seuls les valideurs du type de document le signent.")
    with transaction.atomic():
        etats = [DocumentCIS.Etat.SOUMIS]
        if peut_gerer(par, document):
            etats.append(DocumentCIS.Etat.BROUILLON)
        document = _verrouiller(document, etats)
        if manquants := fusion.manquants(document):
            raise ValidationError(
                f"Champ de fusion sans valeur : {', '.join(manquants)}. Complétez le document (agent concerné…)."
            )
        avant = instantane(document)
        document.signataire = nom_affiche(par)
        if qualite:
            document.qualite_signataire = qualite[:120]
        fusion.appliquer(document)
        document.reference = numeroter(document)
        document.etat = DocumentCIS.Etat.VALIDE
        document.valide_le = timezone.now()
        document.valide_par = par
        document.motif_rejet = ""
        document.save()
        version = _figer(document, VersionDocument.Evenement.SIGNATURE, par)
        journaliser(
            Action.MODIFICATION,
            acteur=par,
            objet=document,
            avant=avant,
            apres=instantane(document) | {"signature": version.empreinte},
        )
    return document


def diffuser(document: DocumentCIS, destinataires, par) -> DocumentCIS:
    """Adresse le document signé. Chaque destinataire est prévenu et doit en accuser la lecture.

    Un valideur peut diffuser directement son brouillon : il est alors validé et signé au passage.
    """
    from kazern.notifications.services import notifier

    if document.etat == DocumentCIS.Etat.DIFFUSE or document.etat == DocumentCIS.Etat.ARCHIVE:
        raise ValidationError("Ce document a déjà été diffusé.")
    destinataires = {u.pk: u for u in destinataires if u is not None and u.is_active}
    concerne = document.agent_concerne.utilisateur if document.agent_concerne_id else None
    if concerne is not None and concerne.is_active:
        destinataires[concerne.pk] = concerne
    if not destinataires and not document.roles_lecteurs:
        raise ValidationError("Choisissez au moins un destinataire, ou des rôles qui liront le document.")
    with transaction.atomic():
        if document.etat != DocumentCIS.Etat.VALIDE:
            if not peut_valider(par, document):
                raise ValidationError("Le document doit d'abord être validé et signé.")
            document = valider(document, par)
        document = _verrouiller(document, [DocumentCIS.Etat.VALIDE])
        avant = instantane(document)
        document.etat = DocumentCIS.Etat.DIFFUSE
        document.diffuse_le = timezone.now()
        document.save(update_fields=["etat", "diffuse_le", "modifie_le"])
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


def classer(document: DocumentCIS, classeur: Classeur | None, par) -> None:
    """Le classement n'est pas le contenu : il se change à tout moment, sans toucher à la signature."""
    if classeur is not None and classeur.cis_id != document.cis_id:
        raise ValidationError("Ce classeur appartient à un autre centre.")
    avant = document.classeur_id
    document.classeur = classeur
    document.save(update_fields=["classeur", "modifie_le"])
    journaliser(
        Action.MODIFICATION,
        acteur=par,
        objet=document,
        avant={"classeur": avant},
        apres={"classeur": classeur and classeur.pk},
    )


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
        raise ValidationError("Seul un brouillon se supprime : un document signé ou diffusé s'archive.")
    journaliser(Action.SUPPRESSION, acteur=par, objet=document, avant=instantane(document))
    document.delete()


# --- Pièces jointes (P7.3) -------------------------------------------------------------------------

PIECE_POIDS_MAX = 10 * 1024 * 1024
PIECES_MAX = 10
# Type MIME → (extensions, contrôle du contenu réel). Aucun format actif (HTML, SVG, script) n'est accepté.
_OOXML = "[Content_Types].xml"
FORMATS_PIECES = {
    "application/pdf": ((".pdf",), lambda c: c.startswith(b"%PDF-")),
    "image/jpeg": ((".jpg", ".jpeg"), lambda c: c.startswith(b"\xff\xd8\xff")),
    "image/png": ((".png",), lambda c: c.startswith(b"\x89PNG\r\n\x1a\n")),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        (".docx",),
        lambda c: _archive_contient(c, _OOXML, "word/document.xml"),
    ),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (
        (".xlsx",),
        lambda c: _archive_contient(c, _OOXML, "xl/workbook.xml"),
    ),
    "application/vnd.oasis.opendocument.text": (
        (".odt",),
        lambda c: _odf(c, b"application/vnd.oasis.opendocument.text"),
    ),
    "application/vnd.oasis.opendocument.spreadsheet": (
        (".ods",),
        lambda c: _odf(c, b"application/vnd.oasis.opendocument.spreadsheet"),
    ),
}
EXTENSIONS_PIECES = ", ".join(sorted({e.lstrip(".").upper() for ext, _ in FORMATS_PIECES.values() for e in ext}))


def _zip(contenu: bytes):
    try:
        return zipfile.ZipFile(BytesIO(contenu)) if contenu.startswith(b"PK\x03\x04") else None
    except zipfile.BadZipFile:
        return None


def _archive_contient(contenu: bytes, *noms) -> bool:
    archive = _zip(contenu)
    return archive is not None and set(noms) <= set(archive.namelist())


def _odf(contenu: bytes, mime: bytes) -> bool:
    archive = _zip(contenu)
    try:
        return archive is not None and archive.read("mimetype").strip() == mime
    except KeyError:
        return False


def nom_de_fichier_sur(nom: str) -> str:
    """Nom conservé pour le téléchargement : sans chemin ni caractère de contrôle, 150 caractères au plus."""
    nom = nom.replace("\\", "/").rsplit("/", 1)[-1]
    nom = "".join(c if c.isprintable() and c not in '"<>:|?*' else "_" for c in nom).strip(". ")
    return (nom or "piece")[-150:]


def joindre(document: DocumentCIS, fichier, par) -> PieceJointe:
    """Joint un fichier au brouillon : format contrôlé par son contenu, chiffré au repos, journalisé."""
    if document.etat != DocumentCIS.Etat.BROUILLON:
        raise ValidationError("Les pièces jointes se changent tant que le document est un brouillon.")
    if PieceJointe.objects.filter(document=document).count() >= PIECES_MAX:
        raise ValidationError(f"{PIECES_MAX} pièces jointes au plus par document.")
    if fichier.size > PIECE_POIDS_MAX:
        raise ValidationError("Fichier trop lourd : 10 Mo au plus.")
    nom = nom_de_fichier_sur(fichier.name or "")
    extension = "." + nom.rsplit(".", 1)[-1].lower() if "." in nom else ""
    type_mime = next((m for m, (ext, _) in FORMATS_PIECES.items() if extension in ext), None)
    if type_mime is None:
        raise ValidationError(f"Format refusé. Formats acceptés : {EXTENSIONS_PIECES}.")
    contenu = fichier.read()
    if len(contenu) > PIECE_POIDS_MAX:
        raise ValidationError("Fichier trop lourd : 10 Mo au plus.")
    if not FORMATS_PIECES[type_mime][1](contenu):
        raise ValidationError("Le contenu du fichier ne correspond pas à son extension.")
    piece = PieceJointe.objects.create(
        document=document,
        nom_fichier=nom,
        type_mime=type_mime,
        taille=len(contenu),
        empreinte=hashlib.sha256(contenu).hexdigest(),
        contenu_chiffre=chiffrer_octets(contenu),
        deposee_par=par,
    )
    journaliser(Action.CREATION, acteur=par, objet=piece, apres={"document": document.pk, "fichier": nom})
    return piece


def retirer_piece(piece: PieceJointe, par) -> None:
    if piece.document.etat != DocumentCIS.Etat.BROUILLON:
        raise ValidationError("Une pièce jointe d'un document soumis ou signé ne se retire plus.")
    journaliser(
        Action.SUPPRESSION, acteur=par, objet=piece, avant={"document": piece.document_id, "fichier": piece.nom_fichier}
    )
    piece.delete()


def lire_piece(piece: PieceJointe, par) -> bytes:
    """Contenu en clair, vérifié contre son empreinte ; chaque lecture est journalisée."""
    contenu = dechiffrer_octets(bytes(piece.contenu_chiffre))
    if hashlib.sha256(contenu).hexdigest() != piece.empreinte:
        raise ValidationError("Pièce jointe altérée : son empreinte ne correspond plus.")
    journaliser(Action.CONSULTATION, acteur=par, objet=piece, apres={"document": piece.document_id})
    return contenu


# --- Modèles de documents (P7.1) -----------------------------------------------------------------


def types_modeles(utilisateur, cis) -> list:
    """Types dont l'utilisateur gère les modèles : ceux qu'il peut rédiger dans le centre."""
    return types_redigeables(utilisateur, cis)


def peut_gerer_modele(utilisateur, modele: ModeleDocument) -> bool:
    return peut_rediger(utilisateur, modele.type, modele.cis)


def modeles_proposes(cis, type_cle: str):
    return ModeleDocument.objects.filter(cis=cis, type=type_cle, actif=True).order_by("nom")


def enregistrer_modele(modele: ModeleDocument, par) -> ModeleDocument:
    modele.corps = nettoyer(modele.corps)
    if est_vide(modele.corps):
        raise ValidationError("Le texte du modèle est vide.")
    if inconnus := fusion.inconnus(modele.objet, modele.corps):
        raise ValidationError(f"Champ de fusion inconnu : {', '.join(inconnus)}.")
    if modele.classeur_id and modele.classeur.cis_id != modele.cis_id:
        raise ValidationError("Ce classeur appartient à un autre centre.")
    avant = None
    if modele.pk:
        ancien = ModeleDocument.objects.get(pk=modele.pk)
        avant = {"nom": ancien.nom, "objet": ancien.objet, "corps": ancien.corps, "actif": ancien.actif}
    else:
        modele.cree_par = par
    modele.full_clean(exclude=["cree_par"])
    with transaction.atomic():
        modele.save()
        journaliser(
            Action.MODIFICATION if avant else Action.CREATION,
            acteur=par,
            objet=modele,
            avant=avant,
            apres={"nom": modele.nom, "objet": modele.objet, "corps": modele.corps, "actif": modele.actif},
        )
    return modele


def basculer_modele(modele: ModeleDocument, par) -> None:
    modele.actif = not modele.actif
    modele.save(update_fields=["actif", "modifie_le"])
    journaliser(
        Action.MODIFICATION, acteur=par, objet=modele, avant={"actif": not modele.actif}, apres={"actif": modele.actif}
    )


def supprimer_modele(modele: ModeleDocument, par) -> None:
    if modele.documents.exists():
        raise ValidationError("Ce modèle a servi à des documents : archivez-le plutôt.")
    journaliser(Action.SUPPRESSION, acteur=par, objet=modele, avant={"nom": modele.nom})
    modele.delete()


def depuis_modele(document: DocumentCIS, modele: ModeleDocument) -> None:
    """Brouillon prérempli : objet, texte et classeur du modèle (les champs de fusion restent à fusionner)."""
    document.modele = modele
    document.objet = modele.objet or document.objet
    document.corps = modele.corps
    if modele.classeur_id and modele.classeur.actif:
        document.classeur = modele.classeur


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
