"""Référentiel de compétences et compétences détenues (spec 3.1, 3.4)."""

from django.conf import settings
from django.db import models


class Categorie(models.TextChoices):
    EMPLOI = "emploi", "Emploi opérationnel"
    CONDUITE = "conduite", "Conduite"
    SPECIALITE = "specialite", "Spécialité"


class Competence(models.Model):
    """Compétence paramétrable par SDIS, avec ses règles de maintien (jamais codées en dur)."""

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="competences")
    code = models.CharField(max_length=30)
    libelle = models.CharField(max_length=120)
    categorie = models.CharField(max_length=20, choices=Categorie.choices)
    domaine = models.CharField(max_length=40, blank=True, help_text="Ex. INC, SAP, SR, DIV")
    duree_validite_mois = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Recyclage : durée de validité après la dernière validation. Vide = permanente.",
    )
    fmpa_heures = models.DecimalField(
        "heures FMPA requises", max_digits=5, decimal_places=1, null=True, blank=True, help_text="Par période"
    )
    fmpa_periode_mois = models.PositiveSmallIntegerField("période FMPA (mois)", default=12)
    prerequis = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="dependantes")
    titres_requis = models.ManyToManyField("personnel.TypeTitre", blank=True, related_name="competences")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["categorie", "domaine", "libelle"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="competence_code_unique")]

    def __str__(self):
        return self.libelle


class Mode(models.TextChoices):
    FORMATION_INITIALE = "fi", "Formation initiale"
    EQUIVALENCE = "equivalence", "Équivalence"
    VAE = "vae", "Validation des acquis"


class CompetenceAgent(models.Model):
    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="competences")
    competence = models.ForeignKey(Competence, on_delete=models.PROTECT, related_name="detenteurs")
    obtenue_le = models.DateField()
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.FORMATION_INITIALE)
    derniere_validation = models.DateField(help_text="Obtention ou dernier recyclage validé")
    suspendue = models.BooleanField(default=False)
    motif_suspension = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["competence"]
        verbose_name = "compétence détenue"
        verbose_name_plural = "compétences détenues"
        constraints = [models.UniqueConstraint(fields=["agent", "competence"], name="competence_agent_unique")]

    def __str__(self):
        return f"{self.competence} — {self.agent}"


class SeanceMaintien(models.Model):
    """Heures de FMPA et manœuvres imputées aux compétences concernées (spec 3.4)."""

    class Nature(models.TextChoices):
        FMPA = "fmpa", "FMPA"
        MANOEUVRE = "manoeuvre", "Manœuvre"
        RECYCLAGE = "recyclage", "Recyclage"

    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="seances_maintien")
    date = models.DateField()
    heures = models.DecimalField(max_digits=5, decimal_places=1)
    nature = models.CharField(max_length=20, choices=Nature.choices, default=Nature.FMPA)
    libelle = models.CharField(max_length=150)
    competences = models.ManyToManyField(Competence, related_name="seances")
    saisie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-date"]
        verbose_name = "séance de maintien des acquis"

    def __str__(self):
        return f"{self.libelle} ({self.heures} h)"
