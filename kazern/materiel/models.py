"""Parc engins (spec 9.1) et postes d'armement (spec 4.1). Complété à l'incrément 5."""

import uuid

from django.db import models


class TypeEngin(models.Model):
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="types_engins")
    code = models.CharField(max_length=20, help_text="Ex. VSAV, FPT, CCF")
    libelle = models.CharField(max_length=100)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="type_engin_unique")]

    def __str__(self):
        return self.code


class Fonction(models.TextChoices):
    CHEF_AGRES = "chef_agres", "Chef d'agrès"
    CONDUCTEUR = "conducteur", "Conducteur"
    CHEF_EQUIPE = "chef_equipe", "Chef d'équipe"
    EQUIPIER = "equipier", "Équipier"


class PosteArmement(models.Model):
    """Poste à tenir sur un type d'engin, avec ses exigences (spec 4.1, 3.2)."""

    type_engin = models.ForeignKey(TypeEngin, on_delete=models.CASCADE, related_name="postes")
    libelle = models.CharField(max_length=80)
    fonction = models.CharField(max_length=20, choices=Fonction.choices)
    ordre = models.PositiveSmallIntegerField(default=0)
    competences = models.ManyToManyField("competences.Competence", related_name="postes")
    titres = models.ManyToManyField("personnel.TypeTitre", blank=True, related_name="postes")
    obligatoire = models.BooleanField(default=True, help_text="Sans ce poste, l'engin n'est pas armable")

    class Meta:
        ordering = ["type_engin", "ordre"]
        verbose_name = "poste d'armement"
        verbose_name_plural = "postes d'armement"

    def __str__(self):
        return f"{self.type_engin.code} — {self.libelle}"


class StatutEngin(models.TextChoices):
    EN_SERVICE = "en_service", "En service"
    MAINTENANCE = "maintenance", "En maintenance"
    INDISPONIBLE = "indisponible", "Indisponible technique"
    REFORME = "reforme", "Réformé"


class Engin(models.Model):
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="engins")
    type = models.ForeignKey(TypeEngin, on_delete=models.PROTECT, related_name="engins")
    indicatif = models.CharField(max_length=30, help_text="Ex. VSAV 1")
    numero_parc = models.CharField(max_length=30, blank=True)
    immatriculation = models.CharField(max_length=20, blank=True)
    statut = models.CharField(max_length=20, choices=StatutEngin.choices, default=StatutEngin.EN_SERVICE)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["cis", "ordre", "indicatif"]

    def __str__(self):
        return self.indicatif

    @property
    def disponible(self) -> bool:
        return self.statut == StatutEngin.EN_SERVICE
