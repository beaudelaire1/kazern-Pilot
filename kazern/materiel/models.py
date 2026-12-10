"""Parc engins (spec 9.1) et postes d'armement (spec 4.1). Complété à l'incrément 5."""

import uuid

from django.db import models
from django.db.models import Q


class TypeEngin(models.Model):
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="types_engins")
    code = models.CharField(max_length=20, help_text="Ex. VSAV, FPT, CCF")
    libelle = models.CharField(max_length=100)
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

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
    kilometrage = models.PositiveIntegerField(null=True, blank=True)
    heures_moteur = models.PositiveIntegerField(null=True, blank=True)
    motif_indisponibilite = models.CharField(max_length=200, blank=True)
    retour_prevu = models.DateField(null=True, blank=True)
    indisponibilite_proposee = models.CharField(
        max_length=200, blank=True, help_text="Proposée après une vérification critique, en attente du chef de garde"
    )

    class Meta:
        ordering = ["cis", "ordre", "indicatif"]

    def __str__(self):
        return self.indicatif

    @property
    def disponible(self) -> bool:
        return self.statut == StatutEngin.EN_SERVICE


# --- Engins : compteurs, échéances, disponibilité technique (spec 9.1, 7.3) ---------------------


class HistoriqueDisponibilite(models.Model):
    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, related_name="historique_disponibilite")
    statut = models.CharField(max_length=20, choices=StatutEngin.choices)
    motif = models.CharField(max_length=200, blank=True)
    retour_prevu = models.DateField(null=True, blank=True)
    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    declare_par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")
    systel_confirme = models.BooleanField("déclaré dans Systel", default=False)

    class Meta:
        ordering = ["-debut"]


class EcheanceEngin(models.Model):
    """Échéance réglementaire : contrôle technique, révision, contrôle d'équipement embarqué."""

    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, related_name="echeances")
    libelle = models.CharField(max_length=100)
    date = models.DateField()
    periodicite_mois = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.libelle} — {self.engin}"


# --- Articles, emplacements, dotations (spec 9.2, 9.3) ----------------------------------------


class Article(models.Model):
    class Categorie(models.TextChoices):
        CONSOMMABLE = "consommable", "Consommable"
        MATERIEL = "materiel", "Matériel"
        EPI = "epi", "Équipement de protection"

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="articles")
    code = models.CharField(max_length=30)
    libelle = models.CharField(max_length=150)
    categorie = models.CharField(max_length=20, choices=Categorie.choices, default=Categorie.CONSOMMABLE)
    serialise = models.BooleanField(default=False, help_text="Suivi à l'unité par numéro de série")
    perissable = models.BooleanField(default=False)
    unite = models.CharField(max_length=20, default="unité")
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

    class Meta:
        ordering = ["libelle"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="article_unique")]

    def __str__(self):
        return self.libelle


class Emplacement(models.Model):
    """Réserve, coffre ou sac : sur un engin ou dans le centre."""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="emplacements")
    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, null=True, blank=True, related_name="emplacements")
    libelle = models.CharField(max_length=100)
    ordre = models.PositiveSmallIntegerField(default=0)
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

    class Meta:
        ordering = ["cis", "engin__ordre", "ordre", "libelle"]

    def __str__(self):
        return f"{self.engin} — {self.libelle}" if self.engin_id else self.libelle


class DotationType(models.Model):
    """Dotation théorique d'un type d'engin."""

    type_engin = models.ForeignKey(TypeEngin, on_delete=models.CASCADE, related_name="dotations")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="+")
    quantite = models.PositiveIntegerField()
    emplacement = models.CharField(max_length=100, help_text="Libellé d'emplacement (ex. Coffre AR gauche)")

    class Meta:
        ordering = ["type_engin", "emplacement", "article__libelle"]
        constraints = [
            models.UniqueConstraint(fields=["type_engin", "article", "emplacement"], name="dotation_type_unique")
        ]


class DotationEngin(models.Model):
    """Surcharge de la dotation pour un engin précis (quantité différente ou article en plus)."""

    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, related_name="dotations_specifiques")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="+")
    quantite = models.PositiveIntegerField()
    emplacement = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["engin", "article", "emplacement"], name="dotation_engin_unique")
        ]


class MaterielSerialise(models.Model):
    class Statut(models.TextChoices):
        EN_SERVICE = "en_service", "En service"
        EN_CONTROLE = "en_controle", "En contrôle"
        HORS_SERVICE = "hors_service", "Hors service"
        REFORME = "reforme", "Réformé"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="exemplaires")
    numero_serie = models.CharField(max_length=60)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="materiels")
    engin = models.ForeignKey(Engin, on_delete=models.SET_NULL, null=True, blank=True, related_name="materiels")
    emplacement = models.CharField(max_length=100, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_SERVICE)
    prochain_controle = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["article__libelle", "numero_serie"]
        constraints = [models.UniqueConstraint(fields=["article", "numero_serie"], name="materiel_serie_unique")]

    def __str__(self):
        return f"{self.article} n° {self.numero_serie}"


class EvenementMateriel(models.Model):
    """Historique d'un matériel sérialisé : affectation, contrôle, panne, réforme."""

    materiel = models.ForeignKey(MaterielSerialise, on_delete=models.CASCADE, related_name="historique")
    date = models.DateTimeField(auto_now_add=True)
    nature = models.CharField(max_length=40)
    commentaire = models.CharField(max_length=250, blank=True)
    par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-date"]


class Mouvement(models.Model):
    """Le stock n'est jamais saisi : il est la somme des mouvements (spec 21.6)."""

    class Nature(models.TextChoices):
        ENTREE = "entree", "Entrée"
        SORTIE = "sortie", "Sortie"
        TRANSFERT = "transfert", "Transfert"
        CONSOMMATION = "consommation", "Consommation"
        PERTE = "perte", "Perte"
        REFORME = "reforme", "Réforme"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, help_text="Identifiant client : rejouer sans doublon")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="mouvements")
    source = models.ForeignKey(Emplacement, on_delete=models.PROTECT, null=True, blank=True, related_name="sorties")
    destination = models.ForeignKey(
        Emplacement, on_delete=models.PROTECT, null=True, blank=True, related_name="entrees"
    )
    quantite = models.PositiveIntegerField()
    nature = models.CharField(max_length=15, choices=Nature.choices)
    peremption = models.DateField(null=True, blank=True)
    commentaire = models.CharField(max_length=200, blank=True)
    date = models.DateTimeField(auto_now_add=True)
    par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.CheckConstraint(
                name="mouvement_coherent",
                condition=models.Q(source__isnull=False) | models.Q(destination__isnull=False),
            )
        ]


class SeuilStock(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="seuils")
    emplacement = models.ForeignKey(Emplacement, on_delete=models.CASCADE, related_name="seuils")
    minimum = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "emplacement"], name="seuil_unique")]


# --- Anomalies et maintenance (spec 9.4, 21.10) ----------------------------------------------


class Anomalie(models.Model):
    class Origine(models.TextChoices):
        VERIFICATION = "verification", "Fiche de vérification"
        RAPPORT = "rapport", "Rapport d'intervention"
        SAISIE = "saisie", "Saisie directe"
        STOCK = "stock", "Écart de stock"

    class Priorite(models.TextChoices):
        BASSE = "basse", "Basse"
        NORMALE = "normale", "Normale"
        HAUTE = "haute", "Haute"
        CRITIQUE = "critique", "Critique"

    class Statut(models.TextChoices):
        OUVERTE = "ouverte", "Ouverte"
        TRANSMISE = "transmise", "Transmise"
        EN_COURS = "en_cours", "En cours"
        RESOLUE = "resolue", "Résolue"
        CLOTUREE = "cloturee", "Clôturée"

    TRANSITIONS = {
        "ouverte": {"transmise", "en_cours", "resolue"},
        "transmise": {"en_cours", "resolue"},
        "en_cours": {"resolue"},
        "resolue": {"cloturee", "ouverte"},
        "cloturee": set(),
    }

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="anomalies")
    engin = models.ForeignKey(Engin, on_delete=models.SET_NULL, null=True, blank=True, related_name="anomalies")
    materiel = models.ForeignKey(
        MaterielSerialise, on_delete=models.SET_NULL, null=True, blank=True, related_name="anomalies"
    )
    article = models.ForeignKey(Article, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    origine = models.CharField(max_length=15, choices=Origine.choices, default=Origine.SAISIE)
    reference_origine = models.CharField(max_length=60, blank=True)
    priorite = models.CharField(max_length=10, choices=Priorite.choices, default=Priorite.NORMALE)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.OUVERTE)
    titre = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    destinataire = models.CharField(max_length=100, blank=True, help_text="Atelier ou service destinataire")
    commentaire_cloture = models.TextField(blank=True)
    cree_par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le"]
        constraints = [
            models.UniqueConstraint(
                fields=["origine", "reference_origine"],
                name="anomalie_reference_unique",
                condition=~models.Q(reference_origine=""),
            )
        ]

    def __str__(self):
        return self.titre

    @property
    def transitions(self) -> list[tuple[str, str]]:
        return [(v, self.Statut(v).label) for v in self.Statut.values if v in self.TRANSITIONS[self.statut]]


class SuiviAnomalie(models.Model):
    anomalie = models.ForeignKey(Anomalie, on_delete=models.CASCADE, related_name="suivi")
    de = models.CharField(max_length=10)
    vers = models.CharField(max_length=10)
    commentaire = models.CharField(max_length=300, blank=True)
    par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]

    @property
    def libelle_vers(self) -> str:
        return Anomalie.Statut(self.vers).label


# --- Arborescence du matériel par engin (P4) -----------------------------------------------------


class PhotoMateriel(models.Model):
    """Photo d'un emplacement ou d'un matériel : JPEG recompressé, sans métadonnées, servi après contrôle d'accès."""

    contenu = models.BinaryField()
    largeur = models.PositiveSmallIntegerField()
    hauteur = models.PositiveSmallIntegerField()
    ajoutee_le = models.DateTimeField(auto_now_add=True)
    ajoutee_par = models.ForeignKey("comptes.Utilisateur", on_delete=models.SET_NULL, null=True, related_name="+")

    def __str__(self):
        return f"Photo matériel {self.pk}"


class PartieArmement(models.TextChoices):
    """Partie de la vérification à laquelle appartient un emplacement (fiche d'armement type)."""

    CONDUCTEUR = "conducteur", "Partie conducteur"
    EQUIPIER = "equipier", "Partie équipier (cellule, coffres)"


class Compartiment(models.Model):
    """Emplacement imbriqué d'un type d'engin ou d'un engin : cabine, coffre, étagère, sac (P4.1).

    L'armement type vit sur le type d'engin ; un engin qui a sa propre arborescence (surcharge)
    la tient d'une copie du type : `origine` relie chaque copie à l'emplacement du type.
    """

    type_engin = models.ForeignKey(
        TypeEngin, on_delete=models.CASCADE, null=True, blank=True, related_name="compartiments"
    )
    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, null=True, blank=True, related_name="compartiments")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="enfants")
    libelle = models.CharField("emplacement", max_length=100)
    partie = models.CharField(
        max_length=12,
        choices=PartieArmement.choices,
        default=PartieArmement.EQUIPIER,
        help_text="Partie de la vérification : conducteur ou équipier. Les sous-emplacements suivent leur parent.",
    )
    couleur = models.CharField(max_length=20, blank=True, help_text="Couleur de repérage (pochette verte…)")
    ordre = models.PositiveSmallIntegerField(default=0)
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'apparaît plus sur les fiches")
    photo = models.ForeignKey(PhotoMateriel, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    origine = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="copies",
        help_text="Emplacement du type copié",
    )

    class Meta:
        ordering = ["ordre", "pk"]
        constraints = [
            models.CheckConstraint(
                name="compartiment_un_proprietaire",
                condition=Q(type_engin__isnull=False, engin__isnull=True)
                | Q(type_engin__isnull=True, engin__isnull=False),
            )
        ]

    def __str__(self):
        return self.libelle

    @property
    def proprietaire(self):
        return self.engin if self.engin_id else self.type_engin


class MaterielAttendu(models.Model):
    """Matériel attendu dans un emplacement, avec ses seuils de contrôle (P4.2).

    Nature « contrôle » : un point vérifié OK ou anomalie, sans quantité (feux, niveaux, pneus).
    Une quantité 0 signifie « non doté » : la ligne reste visible mais n'entre pas dans la fiche.
    """

    class Nature(models.TextChoices):
        MATERIEL = "materiel", "Matériel (quantité)"
        CONTROLE = "controle", "Point de contrôle (OK ou anomalie)"

    compartiment = models.ForeignKey(Compartiment, on_delete=models.CASCADE, related_name="attendus")
    nature = models.CharField(max_length=10, choices=Nature.choices, default=Nature.MATERIEL)
    origine = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="copies",
        help_text="Ligne du type copiée",
    )
    article = models.ForeignKey(Article, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    libelle = models.CharField(max_length=150, blank=True, help_text="Vide : libellé de l'article")
    quantite = models.PositiveIntegerField(default=1)
    pression_min = models.DecimalField("pression minimale (bar)", max_digits=5, decimal_places=1, null=True, blank=True)
    carburant_min = models.PositiveSmallIntegerField("carburant minimal (%)", null=True, blank=True)
    peremption = models.BooleanField("contrôler la péremption", default=False)
    ordre = models.PositiveSmallIntegerField(default=0)
    actif = models.BooleanField(default=True)
    photo = models.ForeignKey(PhotoMateriel, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["ordre", "pk"]
        constraints = [
            models.CheckConstraint(
                name="carburant_min_pourcentage", condition=Q(carburant_min__isnull=True) | Q(carburant_min__lte=100)
            )
        ]

    def __str__(self):
        return self.nom

    @property
    def nom(self) -> str:
        return self.libelle or (self.article.libelle if self.article_id else "Matériel")
