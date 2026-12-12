"""Documents du centre : modèles à champs de fusion, rédaction guidée, circuit de validation et de signature,
versions figées, classement, recherche, pièces jointes chiffrées, diffusion avec accusé de lecture, PDF."""

import base64
import re
import unicodedata
import uuid
from html import unescape

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from .types import TYPES


class Charte(models.Model):
    """Identité graphique d'un CIS sur ses documents : logos, coordonnées, mention de pied de page.

    Les logos sont téléversés par le centre (jamais récupérés sur Internet) et conservés en base.
    """

    cis = models.OneToOneField("organisation.CIS", on_delete=models.CASCADE, related_name="charte")
    intitule = models.CharField(
        "intitulé de l'en-tête",
        max_length=200,
        blank=True,
        help_text="Ex. Service départemental d'incendie et de secours",
    )
    adresse = models.TextField(blank=True)
    telephone = models.CharField("téléphone", max_length=40, blank=True)
    courriel = models.EmailField("e-mail", blank=True)
    ville = models.CharField(max_length=80, blank=True, help_text="Pour « Fait à …, le … »")
    pied_de_page = models.CharField("mention de pied de page", max_length=250, blank=True)
    couleur = models.CharField(
        "couleur du centre",
        max_length=7,
        default="#B3121F",
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Couleur au format #RRVVBB.")],
        help_text="Filets, titres et bandeau des documents. Elle doit rester lisible en blanc dessus.",
    )
    logo_pompiers = models.BinaryField(null=True, blank=True, editable=False)
    logo_cis = models.BinaryField(null=True, blank=True, editable=False)
    maj = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "charte du centre"

    def __str__(self):
        return f"Charte {self.cis}"

    @staticmethod
    def _data_uri(contenu) -> str:
        return f"data:image/png;base64,{base64.b64encode(bytes(contenu)).decode()}" if contenu else ""

    @property
    def logo_pompiers_uri(self) -> str:
        return self._data_uri(self.logo_pompiers)

    @property
    def logo_cis_uri(self) -> str:
        return self._data_uri(self.logo_cis)


class Compteur(models.Model):
    """Dernier numéro attribué, par centre, type de document et année."""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="+")
    type = models.CharField(max_length=20)
    annee = models.PositiveSmallIntegerField()
    dernier = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["cis", "type", "annee"], name="compteur_document_unique")]


def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni balises, espaces réduits : la forme cherchée et la forme indexée."""
    texte = unescape(re.sub(r"<[^>]+>", " ", texte or ""))
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texte).strip().lower()


class Classeur(models.Model):
    """Rubrique de classement des documents d'un centre (P7.2) : « Notes de service 2026 », « Formation »…"""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="classeurs_documents")
    nom = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    ordre = models.PositiveSmallIntegerField(default=0, help_text="Rang dans les listes, du plus petit au plus grand")
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

    class Meta:
        ordering = ["cis", "ordre", "nom"]
        verbose_name = "classeur de documents"
        constraints = [
            models.UniqueConstraint(
                fields=["cis", "nom"], name="classeur_unique", violation_error_message="Ce classeur existe déjà."
            )
        ]

    def __str__(self):
        return self.nom


class ModeleDocument(models.Model):
    """Modèle réutilisable (P7.1) : un objet et un texte avec des champs de fusion, pour un type de document."""

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="modeles_documents")
    type = models.CharField(max_length=20, choices=[(cle, t.libelle) for cle, t in TYPES.items()])
    nom = models.CharField(max_length=120, help_text="Ce qui le désigne dans la liste des modèles")
    objet = models.CharField(max_length=200, blank=True, help_text="Objet proposé ; champs de fusion acceptés")
    corps = models.TextField("texte")
    classeur = models.ForeignKey(
        Classeur, on_delete=models.SET_NULL, null=True, blank=True, related_name="modeles", help_text="Proposé"
    )
    actif = models.BooleanField(default=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type", "nom"]
        verbose_name = "modèle de document"
        constraints = [
            models.UniqueConstraint(
                fields=["cis", "nom"],
                name="modele_document_unique",
                violation_error_message="Un modèle porte déjà ce nom dans le centre.",
            )
        ]

    def __str__(self):
        return self.nom

    @property
    def definition(self):
        return TYPES[self.type]


class DocumentCIS(models.Model):
    class Type(models.TextChoices):
        NOTE_SERVICE = "note_service", "Note de service"
        COMPTE_RENDU = "compte_rendu", "Compte rendu"
        RAPPORT = "rapport", "Rapport"
        CONVOCATION = "convocation", "Convocation"
        REMARQUE = "remarque", "Remarque"
        COURRIER = "courrier", "Courrier"
        ATTESTATION = "attestation", "Attestation"

    class Etat(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        SOUMIS = "soumis", "À valider"
        VALIDE = "valide", "Validé et signé"
        DIFFUSE = "diffuse", "Diffusé"
        ARCHIVE = "archive", "Archivé"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="documents_cis")
    type = models.CharField(max_length=20, choices=Type.choices)
    reference = models.CharField("référence", max_length=40, blank=True)
    objet = models.CharField(max_length=200)
    date_document = models.DateField("date du document")
    corps = models.TextField("texte")
    champs = models.JSONField(default=dict, blank=True)
    roles_lecteurs = models.JSONField(
        "lisible par", default=list, blank=True, help_text="Rôles du centre qui lisent le document une fois diffusé"
    )
    signataire = models.CharField(max_length=120, blank=True)
    qualite_signataire = models.CharField("qualité du signataire", max_length=120, blank=True)
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.BROUILLON)
    agent_concerne = models.ForeignKey(
        "personnel.Agent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents_cis",
        help_text="Convocation, remarque ou attestation nominative",
    )
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    modele = models.ForeignKey(
        ModeleDocument, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents"
    )
    classeur = models.ForeignKey(Classeur, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    soumis_le = models.DateTimeField(null=True, blank=True)
    motif_rejet = models.TextField("motif du renvoi", blank=True)
    valide_le = models.DateTimeField("validé et signé le", null=True, blank=True)
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    diffuse_le = models.DateTimeField(null=True, blank=True)
    texte_recherche = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["-date_document", "-cree_le"]
        verbose_name = "document du centre"
        verbose_name_plural = "documents du centre"
        constraints = [
            models.UniqueConstraint(
                fields=["cis", "reference"], condition=~models.Q(reference=""), name="document_reference_unique"
            )
        ]
        indexes = [models.Index(fields=["cis", "etat", "-date_document"], name="document_cis_etat_date")]

    def __str__(self):
        return f"{self.reference or self.get_type_display()} — {self.objet}"

    def save(self, *args, **kwargs):
        self.indexer()
        champs = kwargs.get("update_fields")
        if champs is not None:
            kwargs["update_fields"] = {*champs, "texte_recherche"}
        super().save(*args, **kwargs)

    @property
    def definition(self):
        return TYPES[self.type]

    @property
    def fige(self) -> bool:
        """Validé et signé, diffusé ou archivé : le contenu ne change plus."""
        return self.etat in (self.Etat.VALIDE, self.Etat.DIFFUSE, self.Etat.ARCHIVE)

    def indexer(self) -> None:
        agent = self.agent_concerne if self.agent_concerne_id else None
        morceaux = [
            self.reference,
            self.get_type_display(),
            self.objet,
            self.corps,
            " ".join(str(v) for v in (self.champs or {}).values()),
            f"{agent.nom} {agent.prenom} {agent.matricule}" if agent else "",
            self.signataire,
        ]
        self.texte_recherche = normaliser(" ".join(m for m in morceaux if m))


class VersionDocument(models.Model):
    """Version figée (P7.2) : le contenu exact à un moment du circuit, avec son empreinte SHA-256.

    Une version ne se modifie jamais. La version « signature » est le texte signé : le document diffusé
    doit lui rester identique, ce que l'empreinte permet de vérifier à tout moment.
    """

    class Evenement(models.TextChoices):
        SOUMISSION = "soumission", "Soumis à validation"
        RENVOI = "renvoi", "Renvoyé à l'auteur"
        SIGNATURE = "signature", "Validé et signé"

    document = models.ForeignKey(DocumentCIS, on_delete=models.CASCADE, related_name="versions")
    numero = models.PositiveSmallIntegerField()
    evenement = models.CharField(max_length=12, choices=Evenement.choices)
    contenu = models.JSONField(help_text="Objet, date, texte, champs, signataire, pièces jointes")
    empreinte = models.CharField("empreinte SHA-256", max_length=64)
    commentaire = models.TextField(blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "numero"]
        verbose_name = "version de document"
        constraints = [models.UniqueConstraint(fields=["document", "numero"], name="version_document_unique")]

    def __str__(self):
        return f"{self.document} — v{self.numero} ({self.get_evenement_display()})"


class PieceJointe(models.Model):
    """Pièce jointe d'un document (P7.3) : chiffrée au repos, servie seulement à qui lit le document."""

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    document = models.ForeignKey(DocumentCIS, on_delete=models.CASCADE, related_name="pieces")
    nom_fichier = models.CharField(max_length=150)
    type_mime = models.CharField(max_length=100)
    taille = models.PositiveIntegerField()
    empreinte = models.CharField("empreinte SHA-256", max_length=64)
    contenu_chiffre = models.BinaryField()
    deposee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    deposee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "deposee_le"]
        verbose_name = "pièce jointe"
        verbose_name_plural = "pièces jointes"

    def __str__(self):
        return self.nom_fichier


class Destinataire(models.Model):
    document = models.ForeignKey(DocumentCIS, on_delete=models.CASCADE, related_name="destinataires")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="documents_recus")
    lu_le = models.DateTimeField("lu le", null=True, blank=True)

    class Meta:
        ordering = ["utilisateur__last_name", "utilisateur__first_name"]
        constraints = [models.UniqueConstraint(fields=["document", "utilisateur"], name="destinataire_unique")]
