"""Organisation SDIS → groupements → CIS (spec 1.1) et paramètres datés (spec 15.1, 21.2)."""

from django.db import models
from django.db.models import Q


class SDIS(models.Model):
    code = models.CharField(max_length=10, unique=True, help_text="Ex. 973")
    nom = models.CharField(max_length=150)
    fuseau_horaire = models.CharField(max_length=64, default="America/Cayenne")

    class Meta:
        verbose_name = "SDIS"
        verbose_name_plural = "SDIS"
        ordering = ["code"]

    def __str__(self):
        return f"SDIS {self.code} — {self.nom}"


class Groupement(models.Model):
    sdis = models.ForeignKey(SDIS, on_delete=models.PROTECT, related_name="groupements")
    nom = models.CharField(max_length=150)
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

    class Meta:
        ordering = ["sdis", "nom"]
        constraints = [models.UniqueConstraint(fields=["sdis", "nom"], name="groupement_nom_unique_par_sdis")]

    def __str__(self):
        return self.nom


class CIS(models.Model):
    """Centre d'incendie et de secours : clé de périmètre de la plupart des données."""

    groupement = models.ForeignKey(Groupement, on_delete=models.PROTECT, related_name="centres")
    code = models.CharField(max_length=20)
    nom = models.CharField(max_length=150)
    actif = models.BooleanField(default=True)

    class Meta:
        verbose_name = "CIS"
        verbose_name_plural = "CIS"
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["groupement", "code"], name="cis_code_unique_par_groupement")]

    def __str__(self):
        return f"CIS {self.nom}"

    @property
    def sdis(self):
        return self.groupement.sdis


class Parametre(models.Model):
    """Règle métier paramétrable avec date d'effet — aucune constante métier dans le code.

    Une valeur s'applique au SDIS entier (`cis` vide) ou à un CIS précis, qui l'emporte.
    Les valeurs ne sont jamais modifiées : on ajoute une nouvelle ligne datée, ce qui
    garde justes les calculs passés (spec 15.1, 21.6).
    """

    cle = models.SlugField(max_length=100, help_text="Ex. confirmation.delai_jours")
    sdis = models.ForeignKey(SDIS, on_delete=models.PROTECT, related_name="parametres")
    cis = models.ForeignKey(CIS, on_delete=models.PROTECT, related_name="parametres", null=True, blank=True)
    valeur = models.JSONField()
    date_effet = models.DateField()
    commentaire = models.CharField(max_length=255, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "paramètre"
        ordering = ["cle", "-date_effet"]
        constraints = [
            models.UniqueConstraint(
                fields=["cle", "sdis", "cis", "date_effet"],
                name="parametre_unique_cis",
                condition=Q(cis__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["cle", "sdis", "date_effet"],
                name="parametre_unique_sdis",
                condition=Q(cis__isnull=True),
            ),
        ]

    def __str__(self):
        portee = self.cis or self.sdis
        return f"{self.cle} = {self.valeur!r} ({portee}, dès le {self.date_effet:%d/%m/%Y})"
