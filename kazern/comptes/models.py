"""Comptes, rôles et périmètres, double authentification, sessions, invitations (spec 0.5, 1.2, 1.3)."""

import hashlib
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone

from kazern.core.chiffrement import ChampTexteChiffre


class Utilisateur(AbstractUser):
    # Identifiant public non devinable, à utiliser dans les URL (jamais l'id séquentiel).
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField("adresse e-mail", blank=True)
    # Mot de passe provisoire (compte créé par import) : à changer avant toute autre page.
    doit_changer_mot_de_passe = models.BooleanField(default=False)

    class Meta:
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"

    def __str__(self):
        return self.get_full_name() or self.username


class Role(models.TextChoices):
    """Rôles de la spec 0.5. Les droits se cumulent ; le périmètre borne chaque rôle."""

    AGENT = "agent", "Agent"
    CHEF_AGRES = "chef_agres", "Chef d'agrès"
    CHEF_GARDE = "chef_garde", "Chef de garde"
    CHEF_CENTRE = "chef_centre", "Chef de centre / adjoint"
    REFERENT_FORMATION = "referent_formation", "Référent formation"
    REFERENT_MATERIEL = "referent_materiel", "Référent matériel"
    GESTIONNAIRE_RH = "gestionnaire_rh", "Gestionnaire RH"
    REFERENT_APTITUDE = "referent_aptitude", "Référent aptitude (SSSM)"
    ENCADREMENT = "encadrement", "Encadrement"
    ADMINISTRATEUR = "administrateur", "Administrateur fonctionnel"
    SUPPORT = "support", "Support TUS"


# Spec 1.2 : double authentification obligatoire pour ces rôles.
ROLES_DOUBLE_AUTHENTIFICATION = frozenset(
    {Role.CHEF_CENTRE, Role.GESTIONNAIRE_RH, Role.ADMINISTRATEUR, Role.REFERENT_APTITUDE}
)

# Hiérarchie opérationnelle : un rôle supérieur inclut les droits des rôles inférieurs.
INCLUSIONS = {
    Role.CHEF_AGRES: {Role.AGENT},
    Role.CHEF_GARDE: {Role.AGENT, Role.CHEF_AGRES},
    Role.CHEF_CENTRE: {Role.AGENT, Role.CHEF_AGRES, Role.CHEF_GARDE},
}


class Habilitation(models.Model):
    """Un rôle accordé sur un périmètre : un CIS, un groupement ou tout le SDIS."""

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="habilitations")
    role = models.CharField(max_length=30, choices=Role.choices)
    sdis = models.ForeignKey("organisation.SDIS", on_delete=models.CASCADE, null=True, blank=True)
    groupement = models.ForeignKey("organisation.Groupement", on_delete=models.CASCADE, null=True, blank=True)
    cis = models.ForeignKey("organisation.CIS", on_delete=models.CASCADE, null=True, blank=True)
    debut = models.DateField(default=timezone.localdate)
    fin = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["utilisateur", "role"]
        constraints = [
            models.CheckConstraint(
                name="habilitation_un_seul_perimetre",
                condition=(
                    Q(sdis__isnull=False, groupement__isnull=True, cis__isnull=True)
                    | Q(sdis__isnull=True, groupement__isnull=False, cis__isnull=True)
                    | Q(sdis__isnull=True, groupement__isnull=True, cis__isnull=False)
                ),
            )
        ]

    def __str__(self):
        return f"{self.get_role_display()} — {self.cis or self.groupement or self.sdis}"


class AppareilTOTP(models.Model):
    utilisateur = models.OneToOneField(Utilisateur, on_delete=models.CASCADE, related_name="totp")
    secret = ChampTexteChiffre()
    confirme_le = models.DateTimeField(null=True, blank=True)
    dernier_pas = models.BigIntegerField(default=0, help_text="Anti-rejeu : dernier pas de temps accepté")

    @property
    def est_actif(self) -> bool:
        return self.confirme_le is not None


class SessionActive(models.Model):
    """Appareils connectés (spec 1.2 : liste des appareils, déconnexion à distance)."""

    cle_session = models.CharField(max_length=64, unique=True)
    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="sessions_actives")
    appareil = models.CharField(max_length=120, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    vu_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-vu_le"]


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


class Invitation(models.Model):
    """Activation de compte par invitation à usage unique (spec 1.2). Seule l'empreinte est stockée."""

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="invitations")
    empreinte = models.CharField(max_length=64, unique=True)
    cree_par = models.ForeignKey(
        Utilisateur, on_delete=models.SET_NULL, null=True, blank=True, related_name="invitations_envoyees"
    )
    cree_le = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    utilisee_le = models.DateTimeField(null=True, blank=True)

    @classmethod
    def creer(cls, utilisateur, cree_par=None) -> tuple["Invitation", str]:
        jeton = secrets.token_urlsafe(32)
        invitation = cls.objects.create(
            utilisateur=utilisateur,
            empreinte=_empreinte(jeton),
            cree_par=cree_par,
            expire_le=timezone.now() + timedelta(days=settings.KAZERN_INVITATION_JOURS),
        )
        return invitation, jeton

    @classmethod
    def valide_pour(cls, jeton: str):
        return cls.objects.filter(
            empreinte=_empreinte(jeton), utilisee_le__isnull=True, expire_le__gt=timezone.now()
        ).first()
