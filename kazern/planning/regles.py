"""Paramètres de planification, lus dans le modèle Parametre avec date d'effet (spec 21.2)."""

from dataclasses import dataclass
from datetime import date

from kazern.organisation.selectors import valeurs_parametres

DEFAUTS = {
    "planning.repos_min_heures": 11,
    "planning.plafond_heures_7j": 72,
    "planning.ecart_equite": 3,
    "planning.feries_locaux": ["06-10"],
    "disponibilites.jour_limite": 15,
    "confirmation.delai_jours": 5,
    "confirmation.relance_heures": 6,
}


@dataclass(frozen=True)
class Regles:
    repos_min_heures: float
    plafond_heures_7j: float
    ecart_equite: int
    feries_locaux: tuple[str, ...]
    jour_limite_disponibilites: int


def regles(cis, a_la_date: date) -> Regles:
    valeurs = valeurs_parametres(DEFAUTS, cis, a_la_date)  # une requête pour toutes les règles

    def v(cle):
        return valeurs[cle]

    return Regles(
        repos_min_heures=float(v("planning.repos_min_heures")),
        plafond_heures_7j=float(v("planning.plafond_heures_7j")),
        ecart_equite=int(v("planning.ecart_equite")),
        feries_locaux=tuple(v("planning.feries_locaux")),
        jour_limite_disponibilites=int(v("disponibilites.jour_limite")),
    )
