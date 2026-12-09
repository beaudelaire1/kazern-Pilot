"""Navigation principale : un module par grande partie du cahier des charges.

`url` vaut None tant que le module n'est pas livré : l'entrée s'affiche avec
la mention « à venir » et l'incrément prévu (spec 23).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    libelle: str
    icone: str
    url: str | None
    increment: int


MODULES = (
    Module("Tableau de bord", "tableau", "core:accueil", 1),
    Module("Planning des gardes", "calendrier", "planning:calendrier", 3),
    Module("Confirmations", "coche", "confirmations:suivi", 4),
    Module("Personnel", "personnes", "personnel:annuaire", 2),
    Module("Compétences et formation", "diplome", "competences:referentiel", 2),
    Module("Engins et matériel", "engin", "materiel:parc", 5),
    Module("Vérifications", "liste", "verifications:a_faire", 5),
    Module("Registre et rapports", "registre", "registre:registre", 6),
    Module("Prévisions POJ", "graphique", None, 7),
    Module("Consignes", "message", None, 8),
    Module("Activité SPV", "horloge", None, 9),
)
