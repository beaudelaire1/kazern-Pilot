"""Jours fériés : nationaux calculés, compléments locaux paramétrables (ex. 10 juin en Guyane)."""

from datetime import date, timedelta
from functools import cache


def paques(annee: int) -> date:
    """Algorithme de Meeus/Jones/Butcher."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    mois = (h + ell - 7 * m + 114) // 31
    jour = (h + ell - 7 * m + 114) % 31 + 1
    return date(annee, mois, jour)


@cache
def feries_nationaux(annee: int) -> frozenset[date]:
    p = paques(annee)
    fixes = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    return frozenset(
        [date(annee, m, j) for m, j in fixes] + [p + timedelta(days=1), p + timedelta(days=39), p + timedelta(days=50)]
    )


def est_ferie(jour: date, locaux: list[str] | tuple[str, ...] = ()) -> bool:
    """`locaux` : jours supplémentaires au format MM-JJ (paramètre « planning.feries_locaux »)."""
    return jour in feries_nationaux(jour.year) or f"{jour:%m-%d}" in locaux
