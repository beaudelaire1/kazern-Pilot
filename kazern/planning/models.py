"""Programmation des gardes (spec 4) et confirmations de présence (spec 5)."""

import hashlib
import secrets

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db import models
from django.db.models import F, Func, Q


class Regime(models.TextChoices):
    GARDE_POSTEE = "garde_postee", "Garde postée"
    ASTREINTE = "astreinte", "Astreinte"
    DISPONIBILITE = "dispo", "Disponibilité ponctuelle"


class ModeleCreneau(models.Model):
    """Modèle de créneau par CIS : 24 h, 12 h jour/nuit, demi-journée, libre (spec 4.1)."""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="modeles_creneaux")
    libelle = models.CharField(max_length=60)
    code = models.CharField(max_length=10, help_text="Affiché dans les calendriers (ex. 24H, J, N)")
    heure_debut = models.TimeField(help_text="Heure de relève, en heure locale du CIS")
    duree_heures = models.PositiveSmallIntegerField(help_text="Durée murale : 24 = même heure le lendemain")
    regime = models.CharField(max_length=20, choices=Regime.choices, default=Regime.GARDE_POSTEE)
    nuit = models.BooleanField(default=False, help_text="Compté comme nuit dans les compteurs")
    jours = models.CharField(max_length=7, default="1111111", help_text="Jours actifs du lundi au dimanche (1 = actif)")
    actif = models.BooleanField(default=True)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["cis", "ordre", "heure_debut"]
        verbose_name = "modèle de créneau"

    def __str__(self):
        return f"{self.libelle} ({self.heure_debut:%H:%M}, {self.duree_heures} h)"


class Equipe(models.Model):
    """Équipe de garde SPP (A, B, C…) tournant selon un cycle."""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="equipes")
    nom = models.CharField(max_length=30)
    membres = models.ManyToManyField("personnel.Agent", blank=True, related_name="equipes")
    chef = models.ForeignKey(
        "personnel.Agent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="equipes_dirigees",
        verbose_name="chef de garde du groupe",
    )
    adjoint = models.ForeignKey(
        "personnel.Agent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="equipes_adjointes",
        verbose_name="adjoint",
    )
    actif = models.BooleanField(default=True, help_text="Décoché : archivé, n'est plus proposé")

    class Meta:
        ordering = ["cis", "nom"]
        verbose_name = "groupe de garde"

    def __str__(self):
        return f"Équipe {self.nom}"


class ObjectifPOJ(models.Model):
    """Potentiel opérationnel journalier, par type d'engin (décision H3, 2026-12-10).

    Un seul objectif par type d'engin et par créneau type : tous les engins du type sont armés de la même
    façon (tous les VSAV identiques). `effectif_min` est l'effectif attendu sur chaque engin armé ;
    `engins_a_armer` borne le nombre d'engins du type à armer (vide : tous les engins du type au centre).
    """

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="objectifs_poj")
    type_engin = models.ForeignKey(
        "materiel.TypeEngin", on_delete=models.CASCADE, related_name="objectifs_poj", verbose_name="type d'engin"
    )
    modele = models.ForeignKey(
        ModeleCreneau,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="objectifs_poj",
        verbose_name="créneau type",
        help_text="Vide : tous les créneaux du centre",
    )
    effectif_min = models.PositiveSmallIntegerField(
        "effectif minimal par engin", help_text="Nombre d'agents à affecter au minimum sur chaque engin armé du type"
    )
    engins_a_armer = models.PositiveSmallIntegerField(
        "engins à armer",
        null=True,
        blank=True,
        help_text="Nombre d'engins du type à armer. Vide : tous les engins du type présents au centre",
    )
    jours = models.CharField(
        max_length=7, default="1111111", help_text="Jours concernés du lundi au dimanche (1 = concerné)"
    )
    mois = models.CharField(
        max_length=12,
        default="111111111111",
        blank=True,
        help_text="Saison : mois concernés de janvier à décembre (1 = concerné). Ex. saison sèche d'août à novembre",
    )
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["cis", "type_engin__code", "modele__ordre"]
        verbose_name = "objectif POJ"
        # Plusieurs objectifs par type et créneau type sont permis s'ils ne se chevauchent pas (jours × mois) :
        # contrôle applicatif `chevauchements`, la base ne sait pas comparer deux masques.
        constraints = [
            models.CheckConstraint(name="objectif_poj_effectif_positif", condition=models.Q(effectif_min__gte=1)),
            models.CheckConstraint(
                name="objectif_poj_engins_positif",
                condition=models.Q(engins_a_armer__isnull=True) | models.Q(engins_a_armer__gte=1),
            ),
        ]

    def __str__(self):
        engins = (
            f" × {self.engins_a_armer} engin{'s' if self.engins_a_armer > 1 else ''}" if self.engins_a_armer else ""
        )
        creneau = self.modele.code if self.modele_id else "tous créneaux"
        saison = "" if set(self.mois) == {"1"} else f" ({self.saison})"
        return f"{self.type_engin.code} — {creneau} : {self.effectif_min} par engin{engins}{saison}"

    def concerne(self, jour) -> bool:
        return self.jours[jour.weekday()] == "1" and self.mois[jour.month - 1] == "1"

    @property
    def saison(self) -> str:
        """« Toute l'année » ou la liste abrégée des mois concernés."""
        if set(self.mois) == {"1"}:
            return "Toute l'année"
        return ", ".join(m for m, c in zip(MOIS_ABREGES, self.mois, strict=True) if c == "1")

    def chevauchements(self):
        """Objectifs actifs du même centre, type et créneau type qui partagent au moins un jour et un mois."""
        autres = ObjectifPOJ.objects.filter(
            cis_id=self.cis_id, type_engin_id=self.type_engin_id, modele_id=self.modele_id, actif=True
        ).exclude(pk=self.pk)
        return [
            o
            for o in autres
            if any(a == b == "1" for a, b in zip(o.jours, self.jours, strict=True))
            and any(a == b == "1" for a, b in zip(o.mois, self.mois, strict=True))
        ]


MOIS_ABREGES = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


class Cycle(models.Model):
    """Cycle SPP (24/48, 12/36…) : séquence d'équipes jour après jour depuis une date de référence (spec 4.1)."""

    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="cycles")
    libelle = models.CharField(max_length=60)
    modele = models.ForeignKey(ModeleCreneau, on_delete=models.CASCADE, related_name="cycles")
    date_reference = models.DateField()
    sequence = models.JSONField(help_text="Liste d'identifiants d'équipe (ou null) : une entrée par occurrence")
    actif = models.BooleanField(default=True)

    def __str__(self):
        return self.libelle

    def equipe_du_jour(self, jour):
        if not self.sequence:
            return None
        return self.sequence[(jour - self.date_reference).days % len(self.sequence)]


class Planning(models.Model):
    """Planning mensuel d'un CIS : brouillon → publié → verrouillé (spec 4.5)."""

    class Etat(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        PUBLIE = "publie", "Publié"
        VERROUILLE = "verrouille", "Verrouillé"

    cis = models.ForeignKey("organisation.CIS", on_delete=models.PROTECT, related_name="plannings")
    mois = models.DateField(help_text="Premier jour du mois")
    etat = models.CharField(max_length=12, choices=Etat.choices, default=Etat.BROUILLON)
    publie_le = models.DateTimeField(null=True, blank=True)
    publie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["cis", "-mois"]
        constraints = [models.UniqueConstraint(fields=["cis", "mois"], name="planning_unique_par_mois")]

    def __str__(self):
        return f"Planning {self.cis.nom} — {self.mois:%m/%Y}"


class Creneau(models.Model):
    planning = models.ForeignKey(Planning, on_delete=models.CASCADE, related_name="creneaux")
    modele = models.ForeignKey(ModeleCreneau, on_delete=models.PROTECT, related_name="creneaux")
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    regime = models.CharField(max_length=20, choices=Regime.choices)
    engins = models.ManyToManyField("materiel.Engin", blank=True, related_name="creneaux", help_text="Engins armés")

    class Meta:
        ordering = ["debut", "modele__ordre"]
        constraints = [
            models.UniqueConstraint(fields=["planning", "modele", "debut"], name="creneau_unique"),
            models.CheckConstraint(name="creneau_fin_apres_debut", condition=Q(fin__gt=F("debut"))),
        ]

    def __str__(self):
        from django.utils import timezone

        return f"{self.modele.code} {timezone.localtime(self.debut):%d/%m %H:%M}"

    @property
    def cis(self):
        return self.planning.cis


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = models.Field()


class AffectationGarde(models.Model):
    """Un agent sur un poste d'un engin, pour un créneau.

    Spec 4.4, 21.6 : la base interdit deux affectations qui se chevauchent pour un même agent,
    y compris en écriture concurrente (contrainte d'exclusion PostgreSQL).
    """

    creneau = models.ForeignKey(Creneau, on_delete=models.CASCADE, related_name="affectations")
    engin = models.ForeignKey("materiel.Engin", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    poste = models.ForeignKey(
        "materiel.PosteArmement", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    agent = models.ForeignKey("personnel.Agent", on_delete=models.PROTECT, related_name="affectations_garde")
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    regime = models.CharField(max_length=20, choices=Regime.choices)
    justification_derogation = models.TextField(blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creneau", "engin__ordre", "poste__ordre"]
        verbose_name = "affectation de garde"
        constraints = [
            ExclusionConstraint(
                name="affectation_sans_chevauchement",
                expressions=[(TsTzRange("debut", "fin"), RangeOperators.OVERLAPS), ("agent", RangeOperators.EQUAL)],
            ),
            models.UniqueConstraint(
                fields=["creneau", "engin", "poste"], name="un_agent_par_poste", condition=Q(poste__isnull=False)
            ),
            models.CheckConstraint(name="affectation_fin_apres_debut", condition=Q(fin__gt=F("debut"))),
        ]

    def __str__(self):
        return f"{self.agent} — {self.creneau}"


class IndisponibiliteGarde(models.Model):
    """Agent de garde présent mais indisponible pour un départ (RF-35, demande du 12/12/2026).

    Déclarée par le chef de garde pendant la garde ; levée en renseignant la fin. L'affectation
    reste : l'agent est compté de garde, seul son engagement immédiat est suspendu.
    """

    class Motif(models.TextChoices):
        CASERNE = "caserne", "Occupé à la caserne"
        AUTRE = "autre", "Autre motif"

    affectation = models.ForeignKey(AffectationGarde, on_delete=models.CASCADE, related_name="indisponibilites")
    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    motif = models.CharField(max_length=20, choices=Motif.choices, default=Motif.CASERNE)
    precision = models.CharField(max_length=150, blank=True, help_text="Ex. réception d'une livraison, formation")
    declaree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    levee_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-debut"]
        verbose_name = "indisponibilité en garde"
        constraints = [
            models.CheckConstraint(
                name="indisponibilite_garde_fin_apres_debut", condition=Q(fin__isnull=True) | Q(fin__gt=F("debut"))
            ),
            models.UniqueConstraint(
                fields=["affectation"], condition=Q(fin__isnull=True), name="une_indisponibilite_ouverte"
            ),
        ]

    def __str__(self):
        return f"{self.affectation.agent} — {self.libelle}"

    @property
    def libelle(self) -> str:
        return self.precision or self.get_motif_display()


class Disponibilite(models.Model):
    """Disponibilité prévisionnelle d'un SPV (spec 4.2). La disponibilité instantanée reste dans mySTART+.

    Deux formes : un créneau type du centre (`modele`), ou une plage (`modele` vide) de jour,
    de nuit ou aux heures choisies. Chacune vaut pour la garde postée ou pour l'astreinte.
    """

    class Nature(models.TextChoices):
        GARDE = "garde", "Garde postée"
        ASTREINTE = "astreinte", "Astreinte"

    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="disponibilites")
    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, related_name="disponibilites")
    modele = models.ForeignKey(
        ModeleCreneau, on_delete=models.CASCADE, related_name="disponibilites", null=True, blank=True
    )
    nature = models.CharField(max_length=10, choices=Nature.choices, default=Nature.GARDE)
    jour = models.DateField()
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    saisie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["jour", "debut"]
        constraints = [
            models.UniqueConstraint(
                fields=["agent", "modele", "jour", "nature"],
                condition=Q(modele__isnull=False),
                name="disponibilite_unique",
            ),
            models.CheckConstraint(name="disponibilite_fin_apres_debut", condition=Q(fin__gt=F("debut"))),
        ]

    def __str__(self):
        quoi = self.modele.code if self.modele_id else "plage"
        return f"{self.agent} — {quoi} {self.jour:%d/%m} ({self.get_nature_display()})"

    @property
    def libre(self) -> bool:
        return self.modele_id is None


class Echange(models.Model):
    """Échange ou remplacement : demande, accord du remplaçant, contrôle d'éligibilité, validation (spec 4.5)."""

    class Etat(models.TextChoices):
        DEMANDE = "demande", "En attente du remplaçant"
        ACCEPTE = "accepte", "En attente de validation"
        VALIDE = "valide", "Validé"
        REFUSE = "refuse", "Refusé"
        ANNULE = "annule", "Annulé"

    affectation = models.ForeignKey(AffectationGarde, on_delete=models.CASCADE, related_name="echanges")
    demandeur = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="echanges_demandes")
    remplacant = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="echanges_proposes")
    motif = models.CharField(max_length=200, blank=True)
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.DEMANDE)
    commentaire = models.CharField(max_length=200, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    traite_le = models.DateTimeField(null=True, blank=True)
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"Échange {self.demandeur} → {self.remplacant}"


class JetonCalendrier(models.Model):
    """Flux ICS personnel par URL secrète révocable (spec 4.6). Seule l'empreinte est stockée."""

    agent = models.OneToOneField("personnel.Agent", on_delete=models.CASCADE, related_name="jeton_calendrier")
    empreinte = models.CharField(max_length=64, unique=True)
    cree_le = models.DateTimeField(auto_now=True)

    @staticmethod
    def empreinte_de(jeton: str) -> str:
        return hashlib.sha256(jeton.encode()).hexdigest()

    @classmethod
    def regenerer(cls, agent) -> str:
        jeton = secrets.token_urlsafe(32)
        cls.objects.update_or_create(agent=agent, defaults={"empreinte": cls.empreinte_de(jeton)})
        return jeton


class Confirmation(models.Model):
    """Confirmation de présence avant la garde (spec 5, cycle de vie 21.10).

    Les champs de la garde sont recopiés : si l'agent refuse, son affectation est supprimée
    (poste libéré) mais la trace de la demande et de la réponse demeure.
    """

    class Etat(models.TextChoices):
        ATTENTE = "attente", "En attente"
        CONFIRMEE = "confirmee", "Confirmée"
        REFUSEE = "refusee", "Refusée"
        NON_CONFIRMEE = "non_confirmee", "Non confirmée"
        REMPLACEE = "remplacee", "Remplacée"

    affectation = models.ForeignKey(
        AffectationGarde, on_delete=models.SET_NULL, null=True, blank=True, related_name="confirmations"
    )
    creneau = models.ForeignKey(Creneau, on_delete=models.CASCADE, related_name="confirmations")
    engin = models.ForeignKey("materiel.Engin", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    poste = models.ForeignKey(
        "materiel.PosteArmement", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    agent = models.ForeignKey("personnel.Agent", on_delete=models.CASCADE, related_name="confirmations")
    debut = models.DateTimeField()
    etat = models.CharField(max_length=15, choices=Etat.choices, default=Etat.ATTENTE)
    demandee_le = models.DateTimeField(auto_now_add=True)
    relance_veille_le = models.DateTimeField(null=True, blank=True)
    relance_finale_le = models.DateTimeField(null=True, blank=True)
    repondu_le = models.DateTimeField(null=True, blank=True)
    canal_reponse = models.CharField(max_length=20, blank=True)
    motif = models.CharField("motif", max_length=200, blank=True)

    class Meta:
        ordering = ["debut"]
        constraints = [models.UniqueConstraint(fields=["creneau", "agent"], name="confirmation_unique")]

    def __str__(self):
        return f"Confirmation {self.agent} — {self.creneau}"

    @property
    def en_alerte(self) -> bool:
        return self.etat in (self.Etat.REFUSEE, self.Etat.NON_CONFIRMEE)


class JetonConfirmation(models.Model):
    """Nonce d'un lien signé (spec 21.5) : consommé en base, donc inutilisable deux fois."""

    confirmation = models.ForeignKey(Confirmation, on_delete=models.CASCADE, related_name="jetons")
    action = models.CharField(max_length=10)  # oui | non
    nonce = models.CharField(max_length=32, unique=True)
    expire_le = models.DateTimeField()
    consomme_le = models.DateTimeField(null=True, blank=True)
