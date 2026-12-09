"""Personnel et RH (spec 2). Aucune donnée médicale : seule la décision d'aptitude (2.2, 20.2)."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from kazern.core.chiffrement import ChampJSONChiffre, ChampTexteChiffre


class Statut(models.TextChoices):
    SPP = "spp", "Sapeur-pompier professionnel"
    SPV = "spv", "Sapeur-pompier volontaire"
    PATS = "pats", "Personnel administratif et technique"
    JSP = "jsp", "Jeune sapeur-pompier"
    SERVICE_CIVIQUE = "service_civique", "Service civique"


class Grade(models.Model):
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="grades")
    code = models.CharField(max_length=20)
    libelle = models.CharField(max_length=80)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="grade_unique")]

    def __str__(self):
        return self.libelle


class Agent(models.Model):
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.PROTECT, related_name="agents")
    utilisateur = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="agent"
    )
    matricule = models.CharField(max_length=30)
    nom = models.CharField(max_length=100)
    prenom = models.CharField("prénom", max_length=100)
    statut = models.CharField(max_length=20, choices=Statut.choices)
    grade = models.ForeignKey(Grade, on_delete=models.PROTECT, null=True, blank=True)
    date_entree = models.DateField("date d'engagement ou de recrutement", null=True, blank=True)
    date_sortie = models.DateField("fin d'engagement ou d'emploi", null=True, blank=True)
    actif = models.BooleanField(default=True)
    # Coordonnées : chiffrées, masquées hors rôles autorisés (spec 2.5, 17.2).
    telephone = ChampTexteChiffre("téléphone", blank=True)
    email_personnel = ChampTexteChiffre("e-mail personnel", blank=True)
    adresse = ChampTexteChiffre(blank=True)
    contact_urgence = ChampTexteChiffre("contact d'urgence", blank=True)
    # Date de la photo d'identité (PhotoAgent) : savoir qu'il y en a une sans charger l'image.
    photo_maj = models.DateTimeField("photo mise à jour le", null=True, blank=True, editable=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom", "prenom"]
        constraints = [models.UniqueConstraint(fields=["sdis", "matricule"], name="agent_matricule_unique")]

    def __str__(self):
        return f"{self.grade.code + ' ' if self.grade else ''}{self.nom.upper()} {self.prenom}"

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom.upper()}"


class PhotoAgent(models.Model):
    """Photo d'identité : JPEG carré, recadré et sans métadonnées (EXIF retiré).

    Conservée en base, jamais dans les fichiers statiques, et servie par une vue qui contrôle
    les droits (kazern.personnel.photos) : l'agent lui-même, ses chefs dans leur périmètre, les RH.
    """

    agent = models.OneToOneField(Agent, on_delete=models.CASCADE, related_name="photo_identite")
    contenu = models.BinaryField()
    maj = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "photo d'identité"


class AffectationCIS(models.Model):
    """Affectation principale ou secondaire (double appartenance fréquente chez les SPV, spec 1.1)."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="affectations")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="affectations")
    principale = models.BooleanField(default=True)
    debut = models.DateField()
    fin = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-principale", "-debut"]
        verbose_name = "affectation"

    def __str__(self):
        return f"{self.cis} ({'principale' if self.principale else 'secondaire'})"


class HistoriqueGrade(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="historique_grades")
    grade = models.ForeignKey(Grade, on_delete=models.PROTECT)
    date_effet = models.DateField()

    class Meta:
        ordering = ["-date_effet"]

    def __str__(self):
        return f"{self.grade} au {self.date_effet:%d/%m/%Y}"


class Engagement(models.Model):
    """Engagement SPV et renouvellements, avec échéance (spec 2.1)."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="engagements")
    debut = models.DateField()
    fin = models.DateField()

    class Meta:
        ordering = ["-debut"]

    def __str__(self):
        return f"{self.debut:%d/%m/%Y} → {self.fin:%d/%m/%Y}"


class StatutAptitude(models.TextChoices):
    APTE = "apte", "Apte"
    APTE_RESTRICTIONS = "apte_restrictions", "Apte avec restrictions"
    INAPTE_TEMPORAIRE = "inapte_temp", "Inapte temporaire"
    INAPTE_DEFINITIF = "inapte_def", "Inapte définitif"


class Aptitude(models.Model):
    """Décision d'aptitude uniquement — jamais de diagnostic (spec 2.2).

    Statut et fonctions interdites chiffrés ; saisie réservée au référent aptitude ; accès journalisés.
    """

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="aptitudes")
    statut = ChampTexteChiffre()
    fonctions_interdites = ChampJSONChiffre(default=list, blank=True)
    decide_le = models.DateField()
    valide_jusqu_au = models.DateField(null=True, blank=True)
    prochaine_visite = models.DateField(null=True, blank=True)
    saisi_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    saisi_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-decide_le", "-saisi_le"]

    def __str__(self):
        return f"Aptitude du {self.decide_le:%d/%m/%Y}"

    @property
    def libelle_statut(self):
        return StatutAptitude(self.statut).label


class TypeTitre(models.Model):
    """Référentiel des permis et habilitations (B, C, CE, permis bateau, habilitation électrique…)."""

    class Categorie(models.TextChoices):
        PERMIS = "permis", "Permis"
        HABILITATION = "habilitation", "Habilitation"

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="types_titres")
    code = models.CharField(max_length=20)
    libelle = models.CharField(max_length=100)
    categorie = models.CharField(max_length=20, choices=Categorie.choices, default=Categorie.PERMIS)

    class Meta:
        ordering = ["categorie", "code"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="type_titre_unique")]

    def __str__(self):
        return self.libelle


class Titre(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="titres")
    type = models.ForeignKey(TypeTitre, on_delete=models.PROTECT)
    obtenu_le = models.DateField(null=True, blank=True)
    valide_jusqu_au = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["type"]
        verbose_name = "permis ou habilitation"
        verbose_name_plural = "permis et habilitations"

    def __str__(self):
        return str(self.type)


class MotifAbsence(models.Model):
    """Motifs génériques (personnel, professionnel, formation, arrêt) — sans détail médical (spec 2.3)."""

    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, related_name="motifs_absence")
    code = models.CharField(max_length=20)
    libelle = models.CharField(max_length=80)

    class Meta:
        ordering = ["libelle"]
        constraints = [models.UniqueConstraint(fields=["sdis", "code"], name="motif_absence_unique")]

    def __str__(self):
        return self.libelle


class Absence(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="absences")
    motif = models.ForeignKey(MotifAbsence, on_delete=models.PROTECT)
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    saisie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-debut"]
        constraints = [models.CheckConstraint(name="absence_fin_apres_debut", condition=Q(fin__gt=models.F("debut")))]

    def __str__(self):
        return f"{self.motif} du {self.debut:%d/%m/%Y}"


class TypeDocument(models.TextChoices):
    ARRETE_NOMINATION = "arrete_nomination", "Arrêté de nomination"
    ARRETE_AVANCEMENT = "arrete_avancement", "Arrêté d'avancement"
    ARRETE_ENGAGEMENT = "arrete_engagement", "Arrêté d'engagement"
    ARRETE = "arrete", "Autre arrêté"
    IDENTITE = "identite", "Pièce d'identité"
    CONTRAT = "contrat", "Contrat"
    ATTESTATION = "attestation", "Attestation"
    CONVENTION = "convention", "Convention employeur"
    DIPLOME = "diplome", "Diplôme"
    AUTRE = "autre", "Autre"


class Document(models.Model):
    """Document chiffré au repos (spec 2.3, 17.2). Le contenu ne quitte la base que déchiffré à la demande."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=20, choices=TypeDocument.choices)
    titre = models.CharField(max_length=150)
    date_document = models.DateField(null=True, blank=True)
    echeance = models.DateField(null=True, blank=True)
    nom_fichier = models.CharField(max_length=200)
    type_mime = models.CharField(max_length=100)
    taille = models.PositiveIntegerField()
    contenu_chiffre = models.BinaryField()
    depose_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    depose_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-depose_le"]

    def __str__(self):
        return self.titre


class DemandeRectification(models.Model):
    """Espace « mes données » : demande de rectification (spec 2.5, RGPD art. 16)."""

    class Etat(models.TextChoices):
        OUVERTE = "ouverte", "Ouverte"
        TRAITEE = "traitee", "Traitée"
        REFUSEE = "refusee", "Refusée"

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="demandes_rectification")
    message = models.TextField()
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.OUVERTE)
    reponse = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    traitee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"Demande du {self.cree_le:%d/%m/%Y}"
