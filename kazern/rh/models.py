"""Ressources humaines du centre : visites médicales, sessions de formation, habillement.

Le dossier numérique du sapeur réutilise les documents chiffrés de kazern.personnel ; les
compétences et l'aptitude restent dans leurs applications : on n'en garde ici que les liens.
"""

import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from kazern.personnel.models import Statut

# --- Visites médicales ----------------------------------------------------------------------------


class VisiteMedicale(models.Model):
    """Rendez-vous de visite d'aptitude. Aucun élément médical : la décision vit dans personnel.Aptitude."""

    class Nature(models.TextChoices):
        PERIODIQUE = "periodique", "Visite périodique (VMA)"
        INCORPORATION = "incorporation", "Visite d'incorporation"
        REPRISE = "reprise", "Visite de reprise"
        AUTRE = "autre", "Autre visite d'aptitude"

    class Etat(models.TextChoices):
        PLANIFIEE = "planifiee", "Planifiée"
        REALISEE = "realisee", "Réalisée"
        NON_PRESENTE = "non_presente", "Agent non présenté"
        ANNULEE = "annulee", "Annulée"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="visites_medicales")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="+")
    nature = models.CharField(max_length=20, choices=Nature.choices, default=Nature.PERIODIQUE)
    rendez_vous = models.DateTimeField("date et heure")
    lieu = models.CharField(max_length=200)
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.PLANIFIEE)
    commentaire = models.CharField(
        "remarque administrative", max_length=250, blank=True, help_text="Jamais d'information médicale."
    )
    convocation = models.ForeignKey(
        "documents_cis.DocumentCIS", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    aptitude = models.ForeignKey(
        "personnel.Aptitude", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["rendez_vous"]
        verbose_name = "visite médicale"

    def __str__(self):
        return f"{self.get_nature_display()} de {self.agent} le {self.rendez_vous:%d/%m/%Y}"


# --- Formations -----------------------------------------------------------------------------------


class SessionFormation(models.Model):
    class Nature(models.TextChoices):
        INITIALE = "initiale", "Formation initiale"
        RECYCLAGE = "recyclage", "Recyclage"
        FMPA = "fmpa", "FMPA (maintien des acquis)"
        AUTRE = "autre", "Autre formation"

    class Etat(models.TextChoices):
        PREVUE = "prevue", "Prévue"
        CLOTUREE = "cloturee", "Clôturée"
        ANNULEE = "annulee", "Annulée"

    class Modalite(models.TextChoices):
        UNIQUE = "unique", "Séance unique"
        BLOC = "bloc", "Bloc sur plusieurs jours de suite"
        WEEK_ENDS = "week_ends", "Chaque week-end"
        SOIREES = "soirees", "En soirée"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="+")
    nature = models.CharField(max_length=20, choices=Nature.choices)
    modalite = models.CharField(
        "modalité",
        max_length=12,
        choices=Modalite.choices,
        default=Modalite.UNIQUE,
        help_text="Séance unique : du début à la fin. Sinon, une séance par jour retenu entre les deux dates, "
        "de l'heure de début à l'heure de fin.",
    )
    jours = models.CharField(
        "jours de séance",
        max_length=7,
        default="1111100",
        help_text="En soirée : 7 chiffres du lundi au dimanche (1 = séance ce soir-là). Ex. 0101000 mardi et jeudi.",
    )
    formateurs = models.CharField(max_length=200, blank=True)
    competence = models.ForeignKey(
        "competences.Competence",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sessions",
        help_text="Compétence obtenue, recyclée ou maintenue à la clôture",
    )
    intitule = models.CharField("intitulé", max_length=150)
    debut = models.DateTimeField("début")
    fin = models.DateTimeField()
    lieu = models.CharField(max_length=200, blank=True)
    places = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Vide : sans limite")
    heures = models.DecimalField(
        "heures validées", max_digits=5, decimal_places=1, default=0, validators=[MinValueValidator(0)]
    )
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.PREVUE)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    cloturee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["debut"]
        verbose_name = "session de formation"
        verbose_name_plural = "sessions de formation"

    def __str__(self):
        return f"{self.intitule} ({self.debut:%d/%m/%Y})"


class SeanceFormation(models.Model):
    """Une séance de la session, déduite de sa modalité : rend l'agent inscrit indisponible au planning."""

    session = models.ForeignKey(SessionFormation, on_delete=models.CASCADE, related_name="seances")
    debut = models.DateTimeField()
    fin = models.DateTimeField()

    class Meta:
        ordering = ["debut"]
        constraints = [
            models.CheckConstraint(name="seance_fin_apres_debut", condition=models.Q(fin__gt=models.F("debut")))
        ]

    def __str__(self):
        return f"{self.session.intitule} — {self.debut:%d/%m/%Y %H:%M}"


class Inscription(models.Model):
    class Presence(models.TextChoices):
        INSCRIT = "inscrit", "Inscrit"
        ATTENTE = "attente", "Liste d'attente"
        PRESENT = "present", "Présent"
        ABSENT = "absent", "Absent"

    session = models.ForeignKey(SessionFormation, on_delete=models.CASCADE, related_name="inscriptions")
    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="inscriptions_formation")
    presence = models.CharField(max_length=10, choices=Presence.choices, default=Presence.INSCRIT)
    inscrit_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["agent__nom", "agent__prenom"]
        constraints = [models.UniqueConstraint(fields=["session", "agent"], name="inscription_unique")]


class Emargement(models.Model):
    """Présence d'un inscrit à une séance, pointée par le formateur ou le référent."""

    seance = models.ForeignKey(SeanceFormation, on_delete=models.CASCADE, related_name="emargements")
    inscription = models.ForeignKey(Inscription, on_delete=models.CASCADE, related_name="emargements")
    present = models.BooleanField()
    pointe_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    pointe_le = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["seance", "inscription"], name="emargement_unique")]


# --- Habillement ----------------------------------------------------------------------------------


class TypeTaille(models.TextChoices):
    VESTE = "veste", "Veste"
    PANTALON = "pantalon", "Pantalon"
    CHAUSSURES = "chaussures", "Chaussures"
    HAUT = "haut", "Polo, tee-shirt"
    TETE = "tete", "Tour de tête"
    GANTS = "gants", "Gants"
    UNIQUE = "unique", "Taille unique"


class ArticleTenue(models.Model):
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="articles_tenue")
    code = models.CharField(max_length=20)
    libelle = models.CharField("libellé", max_length=120)
    type_taille = models.CharField("taille selon", max_length=20, choices=TypeTaille.choices)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = "article de tenue"
        verbose_name_plural = "articles de tenue"
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="article_tenue_code_unique")]

    def __str__(self):
        return self.libelle


class DotationTenue(models.Model):
    """Dotation type : un article et sa quantité, pour tous, pour un statut ou pour un grade.

    La règle la plus précise l'emporte pour un même article : grade, puis statut, puis tous."""

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="dotations_tenue")
    article = models.ForeignKey(ArticleTenue, on_delete=models.PROTECT, related_name="dotations")
    quantite = models.PositiveSmallIntegerField("quantité", default=1, validators=[MinValueValidator(1)])
    statut = models.CharField(max_length=20, blank=True, choices=Statut.choices, help_text="Vide : tous les statuts")
    grade = models.ForeignKey("personnel.Grade", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["article__libelle"]
        verbose_name = "dotation de tenue"
        verbose_name_plural = "dotations de tenue"

    def __str__(self):
        cible = self.grade or (self.get_statut_display() if self.statut else "tous")
        return f"{self.quantite} × {self.article} ({cible})"


class TaillesAgent(models.Model):
    agent = models.OneToOneField("personnel.Agent", on_delete=models.CASCADE, related_name="tailles")
    veste = models.CharField(max_length=10, blank=True)
    pantalon = models.CharField(max_length=10, blank=True)
    chaussures = models.CharField("pointure", max_length=10, blank=True)
    haut = models.CharField("polo, tee-shirt", max_length=10, blank=True)
    tete = models.CharField("tour de tête", max_length=10, blank=True)
    gants = models.CharField(max_length=10, blank=True)
    maj = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "tailles d'un agent"
        verbose_name_plural = "tailles des agents"

    def taille_pour(self, type_taille: str) -> str:
        return "" if type_taille == TypeTaille.UNIQUE else getattr(self, type_taille, "")


class StockTenue(models.Model):
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="+")
    article = models.ForeignKey(ArticleTenue, on_delete=models.PROTECT, related_name="stocks")
    taille = models.CharField(max_length=10, blank=True)
    quantite = models.IntegerField("quantité", default=0)

    class Meta:
        ordering = ["article__libelle", "taille"]
        constraints = [
            models.UniqueConstraint(fields=["cis", "article", "taille"], name="stock_tenue_unique"),
            models.CheckConstraint(condition=models.Q(quantite__gte=0), name="stock_tenue_positif"),
        ]


class DetentionTenue(models.Model):
    """Ce que l'agent a reçu et détient encore, par article et taille."""

    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="tenues")
    article = models.ForeignKey(ArticleTenue, on_delete=models.PROTECT, related_name="+")
    taille = models.CharField(max_length=10, blank=True)
    quantite = models.PositiveIntegerField("quantité", default=0)

    class Meta:
        ordering = ["article__libelle", "taille"]
        constraints = [models.UniqueConstraint(fields=["agent", "article", "taille"], name="detention_tenue_unique")]


class DemandeTenue(models.Model):
    class Motif(models.TextChoices):
        PREMIERE = "premiere", "Première dotation"
        USURE = "usure", "Usure"
        PERTE = "perte", "Perte ou vol"
        TAILLE = "taille", "Changement de taille"
        AUTRE = "autre", "Autre"

    class Etat(models.TextChoices):
        DEMANDEE = "demandee", "Demandée"
        COMMANDEE = "commandee", "Commandée"
        DISPONIBLE = "disponible", "Arrivée, disponible"
        DISTRIBUEE = "distribuee", "Distribuée"
        RECUPEREE = "recuperee", "Ancienne pièce récupérée"
        ANNULEE = "annulee", "Annulée"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="demandes_tenue")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="+")
    article = models.ForeignKey(ArticleTenue, on_delete=models.PROTECT, related_name="demandes")
    taille = models.CharField(max_length=10, blank=True)
    quantite = models.PositiveSmallIntegerField("quantité", default=1, validators=[MinValueValidator(1)])
    motif = models.CharField(max_length=20, choices=Motif.choices)
    precision = models.CharField("précision", max_length=250, blank=True)
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.DEMANDEE)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "demande de tenue"
        verbose_name_plural = "demandes de tenue"

    def __str__(self):
        return f"{self.quantite} × {self.article} {self.taille} pour {self.agent}"


class EtapeDemande(models.Model):
    demande = models.ForeignKey(DemandeTenue, on_delete=models.CASCADE, related_name="etapes")
    etat = models.CharField(max_length=20, choices=DemandeTenue.Etat.choices)
    le = models.DateTimeField(auto_now_add=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    commentaire = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["le", "pk"]


class MouvementTenue(models.Model):
    class Nature(models.TextChoices):
        ENTREE = "entree", "Entrée (livraison)"
        SORTIE = "sortie", "Sortie (distribution)"
        RETOUR = "retour", "Retour en stock"
        REBUT = "rebut", "Mise au rebut"
        INVENTAIRE = "inventaire", "Correction d'inventaire"

    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="+")
    article = models.ForeignKey(ArticleTenue, on_delete=models.PROTECT, related_name="mouvements")
    taille = models.CharField(max_length=10, blank=True)
    nature = models.CharField(max_length=20, choices=Nature.choices)
    quantite = models.IntegerField("quantité", help_text="Positive en entrée, négative en sortie")
    agent = models.ForeignKey("personnel.Agent", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    demande = models.ForeignKey(DemandeTenue, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    commentaire = models.CharField(max_length=250, blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-le", "-pk"]
