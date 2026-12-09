"""Jetons de couleur de la charte (spec 19.4) et calcul de contraste WCAG.

Source de vérité côté Python, vérifiée par les tests contre la feuille de style
(spec 19.5 : test automatisé des contrastes de tous les couples, en clair et en sombre).
"""

COULEURS = {
    "brand-600": "#B3121F",
    "brand-700": "#8E0E18",
    "night-900": "#0F1623",
    "navy-800": "#1C2A44",
    "hiviz-400": "#FFC400",
    "etat-ok": "#15803D",
    "etat-maintenance": "#B45309",
    "etat-attente": "#A16207",
    "etat-alerte": "#C81E1E",
    "etat-inactif": "#6B7280",
}

# Couples (texte, fond) réellement utilisés par l'interface, avec le ratio minimal exigé.
# AA = 4,5 pour le texte courant, AAA = 7 quand c'est atteignable.
# NB : la spec 19.1 vise AAA pour les états, mais les couleurs d'état de la 19.4
# plafonnent à ~5:1 sur blanc. Écart signalé, à trancher au cadrage (maquettes 19.6).
COUPLES_CLAIR = [
    ("#FFFFFF", "brand-600", 4.5),  # bouton principal
    ("brand-700", "#FFFFFF", 7.0),  # texte rouge sur fond clair
    ("night-900", "#FFFFFF", 7.0),  # texte courant
    ("night-900", "hiviz-400", 7.0),  # étiquette « à faire »
    ("etat-ok", "#FFFFFF", 4.5),
    ("etat-maintenance", "#FFFFFF", 4.5),
    ("etat-attente", "#FFFFFF", 4.5),
    ("etat-alerte", "#FFFFFF", 4.5),
    ("etat-inactif", "#FFFFFF", 4.5),
]

# En sombre, les états sont posés en pastille pleine avec texte blanc.
COUPLES_SOMBRE = [
    ("#F1F5F9", "night-900", 7.0),  # texte courant
    ("#F1F5F9", "navy-800", 7.0),  # navigation latérale
    ("#FFFFFF", "brand-600", 4.5),
    ("hiviz-400", "night-900", 7.0),  # anneau de focus et « à faire »
    ("#FFFFFF", "etat-ok", 4.5),
    ("#FFFFFF", "etat-maintenance", 4.5),
    ("#FFFFFF", "etat-alerte", 4.5),
]


def hex_vers_rgb(valeur: str) -> tuple[int, int, int]:
    valeur = COULEURS.get(valeur, valeur).lstrip("#")
    return tuple(int(valeur[i : i + 2], 16) for i in (0, 2, 4))


def luminance(valeur: str) -> float:
    def canal(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (canal(c) for c in hex_vers_rgb(valeur))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(premier: str, second: str) -> float:
    clair, sombre = sorted((luminance(premier), luminance(second)), reverse=True)
    return (clair + 0.05) / (sombre + 0.05)
