"""Documents du centre : rédaction guidée, numérotation, diffusion avec accusé de lecture, PDF."""

import base64
import uuid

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
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    diffuse_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_document", "-cree_le"]
        verbose_name = "document du centre"
        verbose_name_plural = "documents du centre"
        constraints = [
            models.UniqueConstraint(
                fields=["cis", "reference"], condition=~models.Q(reference=""), name="document_reference_unique"
            )
        ]

    def __str__(self):
        return f"{self.reference or self.get_type_display()} — {self.objet}"

    @property
    def definition(self):
        return TYPES[self.type]


class Destinataire(models.Model):
    document = models.ForeignKey(DocumentCIS, on_delete=models.CASCADE, related_name="destinataires")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="documents_recus")
    lu_le = models.DateTimeField("lu le", null=True, blank=True)

    class Meta:
        ordering = ["utilisateur__last_name", "utilisateur__first_name"]
        constraints = [models.UniqueConstraint(fields=["document", "utilisateur"], name="destinataire_unique")]
