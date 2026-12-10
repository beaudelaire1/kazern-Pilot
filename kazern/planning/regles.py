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
    "poj.horizon_jours": 30,
    "poj.anticipation_jours": 7,
}
BORNES_POJ = {"poj.horizon_jours": (1, 60), "poj.anticipation_jours": (1, 30)}


@dataclass(frozen=True)
class Regles:
    repos_min_heures: float
    plafond_heures_7j: float
    ecart_equite: int
    feries_locaux: tuple[str, ...]
    jour_limite_disponibilites: int
    horizon_poj_jours: int = 30
    anticipation_poj_jours: int = 7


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
        horizon_poj_jours=_borne(v, "poj.horizon_jours"),
        anticipation_poj_jours=_borne(v, "poj.anticipation_jours"),
    )


def _borne(v, cle) -> int:
    """Paramètre entier ramené à ses bornes (une valeur saisie hors bornes ne casse pas le calcul)."""
    minimum, maximum = BORNES_POJ[cle]
    try:
        valeur = int(v(cle))
    except (TypeError, ValueError):
        valeur = DEFAUTS[cle]
    return min(max(valeur, minimum), maximum)
