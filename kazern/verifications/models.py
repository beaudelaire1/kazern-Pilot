"""Fiches de vérification (spec 10).

Un gabarit a des versions. Une version publiée est figée : la modifier crée une nouvelle
version brouillon, si bien qu'une fiche remplie garde toujours la structure qu'elle a connue.
Une fiche signée n'est plus jamais modifiée (spec 21.6).

Structure d'une version (JSON) :
    {"sections": [{"id": "s1", "titre": "Cabine", "elements": [
        {"id": "a1b2", "libelle": "Gyrophares", "type": "etat", "critique": true, "aide": ""},
        {"id": "c3d4", "libelle": "Bouteilles O2", "type": "quantite", "attendu": 2, "article": 12},
        {"id": "e5f6", "libelle": "Pression O2", "type": "valeur", "min": 150, "max": 200, "unite": "bar"},
        {"id": "g7h8", "libelle": "Remarques", "type": "texte"},
        {"id": "i9j0", "libelle": "Photo du tableau de bord", "type": "photo"}]}]}
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from kazern.materiel.models import Fonction

TOUS_POSTES = "Tous les postes"


def libelle_poste(fonction: str) -> str:
    return Fonction(fonction).label if fonction in Fonction.values else TOUS_POSTES


class TypeElement(models.TextChoices):
    ETAT = "etat", "OK / NOK / NA"
    QUANTITE = "quantite", "Quantité attendue / constatée"
    VALEUR = "valeur", "Valeur avec seuils"
    TEXTE = "texte", "Texte libre"
    PHOTO = "photo", "Photo"
    SIGNATURE = "signature", "Signature"


class Gabarit(models.Model):
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="gabarits")
    cis = models.ForeignKey(
        "organisation.CIS", on_delete=models.CASCADE, null=True, blank=True, help_text="Vide : tout le SDIS"
    )
    nom = models.CharField(max_length=120)
    type_engin = models.ForeignKey(
        "materiel.TypeEngin", on_delete=models.PROTECT, null=True, blank=True, related_name="gabarits"
    )
    description = models.CharField(max_length=250, blank=True)
    fonction = models.CharField(
        "poste chargé de cette partie",
        max_length=20,
        choices=Fonction.choices,
        blank=True,
        help_text="Valeur par défaut des planifications. Vide : tous les postes de l'engin.",
    )
    actif = models.BooleanField(default=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    @property
    def poste_libelle(self) -> str:
        return libelle_poste(self.fonction)

    def version_publiee(self):
        return self.versions.filter(publiee_le__isnull=False).order_by("-numero").first()

    def brouillon(self):
        return self.versions.filter(publiee_le__isnull=True).order_by("-numero").first()


class VersionGabarit(models.Model):
    gabarit = models.ForeignKey(Gabarit, on_delete=models.CASCADE, related_name="versions")
    numero = models.PositiveIntegerField()
    structure = models.JSONField(default=dict)
    publiee_le = models.DateTimeField(null=True, blank=True)
    publiee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    modifiee_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["gabarit", "-numero"]
        constraints = [models.UniqueConstraint(fields=["gabarit", "numero"], name="version_gabarit_unique")]

    def __str__(self):
        return f"{self.gabarit} — v{self.numero}"

    def save(self, *args, **kwargs):
        if self.pk:
            ancienne = VersionGabarit.objects.filter(pk=self.pk).values("structure", "publiee_le").first()
            if ancienne and ancienne["publiee_le"] is not None and ancienne["structure"] != self.structure:
                raise ValidationError("Une version publiée ne se modifie pas : créez une nouvelle version.")
        super().save(*args, **kwargs)

    @property
    def brouillon(self) -> bool:
        return self.publiee_le is None

    @property
    def etiquette(self) -> str:
        return f"Brouillon v{self.numero}" if self.brouillon else f"v{self.numero} publiée"

    def sections(self) -> list[dict]:
        return self.structure.get("sections", [])

    def elements(self) -> list[dict]:
        return [e for s in self.sections() for e in s.get("elements", [])]


class Periodicite(models.TextChoices):
    PRISE_DE_GARDE = "prise_garde", "À chaque prise de garde"
    QUOTIDIENNE = "quotidienne", "Quotidienne"
    HEBDOMADAIRE = "hebdomadaire", "Hebdomadaire"
    MENSUELLE = "mensuelle", "Mensuelle"
    APRES_INTERVENTION = "apres_intervention", "Après intervention"
    PONCTUELLE = "ponctuelle", "Ponctuelle"


class Planification(models.Model):
    gabarit = models.ForeignKey(Gabarit, on_delete=models.CASCADE, related_name="planifications")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="planifications_verif")
    engin = models.ForeignKey(
        "materiel.Engin",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="planifications_verif",
        help_text="Vide : tous les engins du type du gabarit",
    )
    periodicite = models.CharField(max_length=20, choices=Periodicite.choices)
    fonction = models.CharField(
        max_length=20,
        default="chef_agres",
        blank=True,
        help_text="Poste de la garde en cours à qui la fiche est assignée. Vide : tous les postes de l'engin.",
    )
    jour_semaine = models.PositiveSmallIntegerField(default=0, help_text="Hebdomadaire : 0 = lundi")
    jour_mois = models.PositiveSmallIntegerField(default=1, help_text="Mensuelle : jour du mois")
    date_ponctuelle = models.DateField(null=True, blank=True)
    delai_heures = models.PositiveSmallIntegerField(default=2, help_text="À faire dans les N heures")
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["cis", "gabarit__nom"]

    def __str__(self):
        return f"{self.gabarit} — {self.get_periodicite_display()}"

    @property
    def poste_libelle(self) -> str:
        return libelle_poste(self.fonction)


class Fiche(models.Model):
    class Statut(models.TextChoices):
        A_FAIRE = "a_faire", "À faire"
        SIGNEE = "signee", "Signée"
        ANNULEE = "annulee", "Annulée"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    version = models.ForeignKey(VersionGabarit, on_delete=models.PROTECT, related_name="fiches")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="fiches_verif")
    engin = models.ForeignKey(
        "materiel.Engin", on_delete=models.PROTECT, null=True, blank=True, related_name="fiches_verif"
    )
    planification = models.ForeignKey(
        Planification, on_delete=models.SET_NULL, null=True, blank=True, related_name="fiches"
    )
    creneau = models.ForeignKey("planning.Creneau", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    prevue_le = models.DateField()
    echeance = models.DateTimeField(null=True, blank=True)
    assignee_a = models.ForeignKey(
        "personnel.Agent", on_delete=models.SET_NULL, null=True, blank=True, related_name="fiches_assignees"
    )
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.A_FAIRE)
    attendus = models.JSONField(default=dict, help_text="Quantités attendues figées à la création")
    # Saisie
    saisie_uid = models.UUIDField(null=True, blank=True, unique=True, help_text="Identifiant client de la saisie")
    empreinte_saisie = models.CharField(max_length=64, blank=True, default="", editable=False)
    reponses = models.JSONField(default=dict, blank=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    debut = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    signature = models.TextField(blank=True, help_text="Image de la signature (data URL)")
    signee_le = models.DateTimeField(null=True, blank=True)
    hors_ligne = models.BooleanField(default=False, help_text="Saisie faite sans réseau puis synchronisée")
    nb_non_conformes = models.PositiveSmallIntegerField(default=0)
    relances = models.PositiveSmallIntegerField(default=0)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-prevue_le", "engin__ordre"]
        constraints = [
            models.UniqueConstraint(
                fields=["planification", "engin", "prevue_le", "creneau"],
                name="fiche_planifiee_unique",
                nulls_distinct=False,
                condition=models.Q(planification__isnull=False),
            )
        ]
        indexes = [models.Index(fields=["cis", "statut", "prevue_le"])]

    def __str__(self):
        return f"{self.version.gabarit} — {self.engin or self.cis} — {self.prevue_le:%d/%m/%Y}"

    def save(self, *args, **kwargs):
        if self.pk and Fiche.objects.filter(pk=self.pk, statut=self.Statut.SIGNEE).exists():
            raise ValidationError("Une fiche signée n'est jamais modifiée.")
        super().save(*args, **kwargs)

    @property
    def fonction(self) -> str:
        """Poste chargé de la fiche : celui de sa planification, sinon celui du gabarit."""
        if self.planification_id:
            return self.planification.fonction
        return self.version.gabarit.fonction

    @property
    def poste_libelle(self) -> str:
        return libelle_poste(self.fonction)

    @property
    def signee(self) -> bool:
        return self.statut == self.Statut.SIGNEE

    @property
    def duree_minutes(self) -> int | None:
        if self.debut and self.fin:
            return max(0, round((self.fin - self.debut).total_seconds() / 60))
        return None

    def en_retard(self, maintenant) -> bool:
        return self.statut == self.Statut.A_FAIRE and self.echeance is not None and self.echeance < maintenant


class PhotoFiche(models.Model):
    fiche = models.ForeignKey(Fiche, on_delete=models.PROTECT, related_name="photos")
    element = models.CharField(max_length=20)
    image = models.FileField(upload_to="verifications/%Y/%m/")
    ajoutee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["fiche", "element"], name="photo_fiche_unique")]


class Conflit(models.Model):
    """Saisie reçue mais pas enregistrée d'office : conservée telle quelle, un chef décide (spec 10.3, 21.5).

    - doublon : la fiche était déjà signée ;
    - hors garde (T41) : signée pendant la garde, reçue après ; le chef de garde la valide ou la refuse.
    """

    class Motif(models.TextChoices):
        DOUBLON = "doublon", "Fiche déjà signée"
        HORS_GARDE = "hors_garde", "Reçue après la garde"

    class Statut(models.TextChoices):
        A_ARBITRER = "a_arbitrer", "En attente"
        VALIDEE = "validee", "Validée par le chef de garde"
        REFUSEE = "refusee", "Refusée par le chef de garde"
        ECARTEE = "ecartee", "Écartée : la fiche signée fait foi"
        AJOUTEE = "ajoutee", "Enregistrée comme fiche distincte"

    fiche = models.ForeignKey(Fiche, on_delete=models.PROTECT, related_name="conflits")
    saisie_uid = models.UUIDField(unique=True)
    motif = models.CharField(max_length=12, choices=Motif.choices, default=Motif.DOUBLON)
    donnees = models.JSONField()
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    recu_le = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.A_ARBITRER)
    arbitre_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    arbitre_le = models.DateTimeField(null=True, blank=True)
    fiche_creee = models.ForeignKey(Fiche, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-recu_le"]
