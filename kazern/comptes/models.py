"""Comptes utilisateurs (spec 1.2).

Modèle personnalisé posé dès le départ : Django ne permet pas d'en changer ensuite
sans douleur. Le lien avec la fiche agent (module `personnel`) viendra à l'incrément 2.
"""

import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class Utilisateur(AbstractUser):
    # Identifiant public non devinable, à utiliser dans les URL (jamais l'id séquentiel).
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField("adresse e-mail", blank=True)

    class Meta:
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"

    def __str__(self):
        return self.get_full_name() or self.username
