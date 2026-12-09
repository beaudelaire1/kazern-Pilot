"""Registre des interventions, main courante et rapports (spec 7, 8, 20.2).

Une intervention n'entre dans Kazern Pilot qu'une fois terminée : aucun statut « en cours ».
Un rapport validé est verrouillé ; le corriger crée une nouvelle version annotée.
Les victimes ne sont décrites que par des données minimales, sans aucun champ médical.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Nature(models.TextChoices):
    SAP = "sap", "Secours à personne"
    INCENDIE = "incendie", "Incendie"
    AVP = "avp", "Accident de la route"
    DIVERS = "divers", "Opération diverse"


# Champs propres à chaque nature (spec 8.1) : (clé, libellé, type, choix éventuels).
CHAMPS_PAR_NATURE = {
    Nature.SAP: [
        (
            "lieu",
            "Lieu de prise en charge",
            "choix",
            ["Domicile", "Voie publique", "Établissement recevant du public", "Travail", "Autre"],
        ),
        ("contexte", "Contexte", "choix", ["Malaise", "Chute", "Détresse", "Accident domestique", "Autre"]),
    ],
    Nature.INCENDIE: [
        ("objet", "Objet du feu", "choix", ["Habitation", "Végétation", "Véhicule", "Établissement", "Autre"]),
        ("surface", "Surface concernée (m²)", "nombre", None),
        ("eau", "Eau utilisée (m³)", "nombre", None),
    ],
    Nature.AVP: [
        ("vehicules", "Véhicules impliqués", "nombre", None),
        ("desincarceration", "Désincarcération", "booleen", None),
        ("balisage", "Balisage mis en place", "booleen", None),
    ],
    Nature.DIVERS: [
        (
            "type",
            "Type d'opération",
            "choix",
            ["Animal", "Inondation", "Ouverture de porte", "Nid d'insectes", "Autre"],
        ),
    ],
}

PARTENAIRES = ["SAMU / SMUR", "Gendarmerie", "Police", "ERDF / Enedis", "Mairie", "Dépanneur", "Autre SDIS"]


class Intervention(models.Model):
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.PROTECT, related_name="+")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="interventions")
    numero_systel = models.CharField("n° Systel", max_length=30)
    nature = models.CharField(max_length=12, choices=Nature.choices)
    commune = models.CharField(max_length=80)
    adresse = models.CharField(max_length=200, blank=True)
    alerte = models.DateTimeField("alerte")
    depart = models.DateTimeField("départ", null=True, blank=True)
    arrivee = models.DateTimeField("arrivée sur les lieux", null=True, blank=True)
    fin = models.DateTimeField("fin d'intervention", null=True, blank=True)
    retour = models.DateTimeField("retour au centre", null=True, blank=True)
    creneau = models.ForeignKey("planning.Creneau", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-alerte"]
        constraints = [
            models.UniqueConstraint(fields=["sdis", "numero_systel"], name="intervention_systel_unique"),
            models.CheckConstraint(
                name="intervention_horaires_ordonnes",
                condition=(
                    (models.Q(depart__isnull=True) | models.Q(depart__gte=models.F("alerte")))
                    & (models.Q(arrivee__isnull=True) | models.Q(arrivee__gte=models.F("alerte")))
                    & (models.Q(fin__isnull=True) | models.Q(fin__gte=models.F("alerte")))
                    & (models.Q(retour__isnull=True) | models.Q(retour__gte=models.F("alerte")))
                ),
            ),
        ]
        indexes = [models.Index(fields=["cis", "alerte"])]

    def __str__(self):
        return f"{self.numero_systel} — {self.get_nature_display()} — {self.commune}"

    def clean(self):
        jalons = [(n, getattr(self, n)) for n in ("alerte", "depart", "arrivee", "fin", "retour")]
        precedent = None
        for nom, valeur in jalons:
            if valeur is None:
                continue
            if precedent and valeur < precedent[1]:
                raise ValidationError({nom: f"Doit suivre « {self._meta.get_field(precedent[0]).verbose_name} »."})
            precedent = (nom, valeur)

    @staticmethod
    def _minutes(a, b):
        return round((b - a).total_seconds() / 60) if a and b else None

    @property
    def delai_depart(self):
        return self._minutes(self.alerte, self.depart)

    @property
    def delai_arrivee(self):
        return self._minutes(self.alerte, self.arrivee)

    @property
    def duree_sur_place(self):
        return self._minutes(self.arrivee, self.fin)

    @property
    def duree_totale(self):
        return self._minutes(self.alerte, self.retour or self.fin)


class EnginEngage(models.Model):
    intervention = models.ForeignKey(Intervention, on_delete=models.CASCADE, related_name="engins")
    engin = models.ForeignKey("materiel.Engin", on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["engin__ordre"]
        constraints = [models.UniqueConstraint(fields=["intervention", "engin"], name="engin_engage_unique")]


class PersonnelEngage(models.Model):
    intervention = models.ForeignKey(Intervention, on_delete=models.CASCADE, related_name="personnel")
    agent = models.ForeignKey("personnel.Agent", on_delete=models.PROTECT, related_name="interventions")
    engin = models.ForeignKey("materiel.Engin", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fonction = models.CharField(max_length=20, blank=True)
    libelle_poste = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["engin__ordre", "agent__nom"]
        constraints = [models.UniqueConstraint(fields=["intervention", "agent"], name="personnel_engage_unique")]


# --- Main courante et passation (spec 7.4) ----------------------------------------------------


class EvenementMainCourante(models.Model):
    """Écrit une fois, jamais modifié : on corrige par un nouvel événement qui renvoie au premier."""

    class Categorie(models.TextChoices):
        PASSATION = "passation", "Passation de garde"
        VISITE = "visite", "Visite"
        INCIDENT = "incident", "Incident au centre"
        LIVRAISON = "livraison", "Livraison"
        CONSIGNE = "consigne", "Consigne"
        INTERVENTION = "intervention", "Intervention enregistrée"
        AUTRE = "autre", "Autre"

    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="main_courante")
    horodatage = models.DateTimeField(db_index=True)
    categorie = models.CharField(max_length=15, choices=Categorie.choices)
    texte = models.TextField()
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    saisi_le = models.DateTimeField(auto_now_add=True)
    rectifie = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="rectifications")
    intervention = models.ForeignKey(Intervention, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-horodatage", "-saisi_le"]

    def save(self, *args, **kwargs):
        if self.pk and EvenementMainCourante.objects.filter(pk=self.pk).exists():
            raise ValidationError("La main courante ne se modifie pas : ajoutez un rectificatif.")
        super().save(*args, **kwargs)


class Passation(models.Model):
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="passations")
    creneau = models.ForeignKey("planning.Creneau", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    horodatage = models.DateTimeField()
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    points = models.TextField("points à transmettre")
    materiel_manquant = models.TextField("matériel manquant", blank=True)
    engins_hors_service = models.JSONField(default=list, help_text="Photographie au moment de la passation")
    anomalies_ouvertes = models.PositiveSmallIntegerField(default=0)
    recue_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    recue_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-horodatage"]


# --- Rapports d'intervention (spec 8) ------------------------------------------------------


class Rapport(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "En rédaction"
        A_VALIDER = "a_valider", "À valider"
        VERROUILLE = "verrouille", "Validé et verrouillé"
        REMPLACE = "remplace", "Remplacé par une version corrigée"

    intervention = models.ForeignKey(Intervention, on_delete=models.CASCADE, related_name="rapports")
    engin = models.ForeignKey("materiel.Engin", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    version = models.PositiveSmallIntegerField(default=1)
    precedent = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="suivant")
    motif_correction = models.CharField(max_length=250, blank=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.BROUILLON)
    redacteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    situation = models.TextField("situation à l'arrivée", blank=True)
    actions = models.TextField("actions menées", blank=True)
    moyens = models.TextField("moyens et matériels", blank=True)
    partenaires = models.JSONField(default=list, blank=True)
    observations = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True, help_text="Champs propres à la nature")
    soumis_le = models.DateTimeField(null=True, blank=True)
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    valide_le = models.DateTimeField(null=True, blank=True)
    commentaire_validation = models.CharField(max_length=250, blank=True)
    relances = models.PositiveSmallIntegerField(default=0)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-intervention__alerte", "engin__ordre", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["intervention", "engin"],
                name="un_rapport_courant_par_engin",
                nulls_distinct=False,
                condition=~models.Q(statut="remplace"),
            )
        ]

    def __str__(self):
        return f"Rapport {self.intervention.numero_systel}{' — ' + str(self.engin) if self.engin_id else ''} v{self.version}"

    def save(self, *args, **kwargs):
        if self.pk:
            ancien = Rapport.objects.filter(pk=self.pk).values_list("statut", flat=True).first()
            if ancien in (self.Statut.VERROUILLE, self.Statut.REMPLACE) and not getattr(self, "_remplacement", False):
                raise ValidationError("Un rapport validé est verrouillé : créez une version corrigée.")
        super().save(*args, **kwargs)

    @property
    def modifiable(self) -> bool:
        return self.statut in (self.Statut.BROUILLON, self.Statut.A_VALIDER)


class Victime(models.Model):
    """Données minimales (spec 8.2, 20.2) : aucun nom, aucun bilan médical, aucun texte libre."""

    class Tranche(models.TextChoices):
        NOURRISSON = "0-2", "0 à 2 ans"
        ENFANT = "3-14", "3 à 14 ans"
        JEUNE = "15-24", "15 à 24 ans"
        ADULTE = "25-64", "25 à 64 ans"
        SENIOR = "65+", "65 ans et plus"
        INCONNU = "nc", "Non connu"

    class Sexe(models.TextChoices):
        FEMME = "f", "Femme"
        HOMME = "h", "Homme"
        INCONNU = "nc", "Non connu"

    class Gravite(models.TextChoices):
        INDEMNE = "indemne", "Impliqué indemne"
        LEGERE = "legere", "Blessé léger"
        GRAVE = "grave", "Blessé grave"
        DECEDE = "decede", "Décédé"

    class Devenir(models.TextChoices):
        SUR_PLACE = "sur_place", "Laissé sur place"
        TRANSPORT = "transport", "Transporté"
        REFUS = "refus", "Refus de transport"
        CONFIE = "confie", "Confié à un autre service"

    rapport = models.ForeignKey(Rapport, on_delete=models.CASCADE, related_name="victimes")
    nombre = models.PositiveSmallIntegerField(default=1)
    tranche_age = models.CharField(max_length=5, choices=Tranche.choices, default=Tranche.INCONNU)
    sexe = models.CharField(max_length=2, choices=Sexe.choices, default=Sexe.INCONNU)
    gravite = models.CharField(max_length=10, choices=Gravite.choices)
    devenir = models.CharField(max_length=10, choices=Devenir.choices)


class MaterielRapport(models.Model):
    class Nature(models.TextChoices):
        CONSOMME = "consomme", "Consommé"
        ENDOMMAGE = "endommage", "Endommagé"

    rapport = models.ForeignKey(Rapport, on_delete=models.CASCADE, related_name="materiels")
    nature = models.CharField(max_length=10, choices=Nature.choices)
    article = models.ForeignKey("materiel.Article", on_delete=models.PROTECT, related_name="+")
    emplacement = models.ForeignKey(
        "materiel.Emplacement", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantite = models.PositiveIntegerField(default=1)
    commentaire = models.CharField(max_length=200, blank=True)
