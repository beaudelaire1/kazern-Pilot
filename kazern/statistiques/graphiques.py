"""Graphiques SVG produits par le serveur : barres empilées ou groupées, verticales ou horizontales.

- Axes gradués, valeurs (total en bout de barre), légende et tableau de données équivalent.
- `<title>` et `<desc>` reliés par `aria-labelledby` ; chaque segment porte son `<title>` (infobulle au survol).
- Aucun style en ligne (CSP) : la géométrie est en attributs SVG, les couleurs en classes
  `serie-1` à `serie-8`, déclinées en thème clair et sombre dans kazern.css.
- Les couleurs suivent l'ordre fixe des séries, jamais leur rang.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from math import ceil, floor, log10

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

LARGEUR = 640
ECART = 2  # espace entre deux segments ou deux barres voisines


@dataclass
class Serie:
    libelle: str
    valeurs: list[float]
    rang: int = 0  # couleur `serie-<rang>` : fixée par l'ordre déclaré, conservée si une série vide est retirée


@dataclass
class Graphique:
    cle: str
    titre: str
    description: str
    categories: list[str]
    series: list[Serie]
    unite: str = ""  # suffixe des valeurs, par exemple " %"
    empile: bool = True
    horizontal: bool = False
    maximum: float | None = None  # échelle imposée (100 pour une part en %)
    entiers: bool = True  # graduations entières (effectifs, nombres d'interventions)
    titre_categories: str = ""
    note: str = ""
    ident: str = field(default_factory=lambda: f"g{uuid.uuid4().hex[:8]}")

    def __post_init__(self):
        for i, serie in enumerate(self.series, start=1):
            serie.rang = serie.rang or i
        # Une série toute à zéro n'apporte rien (ni barre, ni ligne de légende) ; les couleurs des autres ne bougent pas.
        pleines = [serie for serie in self.series if any(serie.valeurs)]
        if pleines:
            self.series = pleines

    @property
    def vide(self) -> bool:
        return not any(v for s in self.series for v in s.valeurs)

    @property
    def avec_total(self) -> bool:
        return self.empile and len(self.series) > 1 and self.unite != " %"

    def totaux(self) -> list[float]:
        return [sum(s.valeurs[i] for s in self.series) for i in range(len(self.categories))]

    @property
    def legende(self) -> list[tuple[str, str]]:
        return [(f"serie-{s.rang}", s.libelle) for s in self.series] if len(self.series) > 1 else []

    @property
    def entetes(self) -> list[str]:
        noms = [s.libelle + (" (%)" if self.unite == " %" else "") for s in self.series]
        return [self.titre_categories or "Catégorie", *noms, *(["Total"] if self.avec_total else [])]

    @property
    def lignes(self) -> list[list]:
        totaux = self.totaux()
        return [
            [c, *(s.valeurs[i] for s in self.series), *([totaux[i]] if self.avec_total else [])]
            for i, c in enumerate(self.categories)
        ]

    @property
    def svg(self) -> SafeString:
        return dessiner(self)


def nombre(v: float, unite: str = "") -> str:
    """12, 12,5 ou 12,5 % : écriture française, sans zéros inutiles."""
    texte = f"{round(v, 1):g}".replace(".", ",")
    return texte + unite.replace(" ", " ")  # espace fine insécable avant l'unité


def graduations(maximum: float, entiers: bool = True, cible: int = 5) -> list[float]:
    """Graduations « rondes » de 0 au premier multiple du pas qui couvre `maximum`."""
    if maximum <= 0:
        return [0, 1]
    brut = maximum / cible
    puissance = 10 ** floor(log10(brut))
    multiples = (1, 2, 5, 10) if entiers else (1, 2, 2.5, 5, 10)
    pas = next(m * puissance for m in multiples if m * puissance >= brut)
    if entiers:
        pas = max(1, round(pas))
    n = ceil(maximum / pas - 1e-9)
    return [round(i * pas, 6) for i in range(n + 1)]


def _texte(x, y, contenu, classe, ancre="middle", extra="") -> str:
    return f'<text class="{classe}" x="{x:.1f}" y="{y:.1f}" text-anchor="{ancre}"{extra}>{escape(contenu)}</text>'


def _rect(x, y, largeur, h, classe, info) -> str:
    largeur, h = max(largeur, 0), max(h, 0)
    return (
        f'<rect class="marque {classe}" x="{x:.1f}" y="{y:.1f}" width="{largeur:.1f}" height="{h:.1f}" rx="2">'
        f"<title>{escape(info)}</title></rect>"
    )


def _info(g: Graphique, i: int, s: Serie, v: float) -> str:
    prefixe = f"{g.categories[i]} — {s.libelle}" if len(g.series) > 1 else g.categories[i]
    return f"{prefixe} : {nombre(v, g.unite)}"


def _echelle(g: Graphique) -> list[float]:
    if g.maximum is not None:
        return graduations(g.maximum, g.entiers)
    if g.empile:
        haut = max(g.totaux(), default=0)
    else:
        haut = max((v for s in g.series for v in s.valeurs), default=0)
    return graduations(haut, g.entiers)


def dessiner(g: Graphique) -> SafeString:
    graduation = _echelle(g)
    haut = graduation[-1] or 1
    corps = _horizontal(g, graduation, haut) if g.horizontal else _vertical(g, graduation, haut)
    hauteur, contenu = corps
    # Tout texte variable passe par escape() ; la géométrie est numérique.
    return mark_safe(  # noqa: S308
        f'<svg class="graphique-svg" viewBox="0 0 {LARGEUR} {hauteur}" role="img" '
        f'aria-labelledby="{g.ident}-t {g.ident}-d" focusable="false">'
        f'<title id="{g.ident}-t">{escape(g.titre)}</title><desc id="{g.ident}-d">{escape(g.description)}</desc>'
        f"{contenu}</svg>"
    )


def _vertical(g: Graphique, graduation, haut) -> tuple[int, str]:
    gauche, droite, dessus, dessous, hauteur_trace = 48, 12, 22, 40, 220
    hauteur = dessus + hauteur_trace + dessous
    largeur_trace = LARGEUR - gauche - droite
    base = dessus + hauteur_trace
    n = max(len(g.categories), 1)
    bande = largeur_trace / n
    parties = []
    for t in graduation:
        y = base - t / haut * hauteur_trace
        parties.append(f'<line class="grille" x1="{gauche}" y1="{y:.1f}" x2="{LARGEUR - droite}" y2="{y:.1f}"/>')
        parties.append(_texte(gauche - 6, y + 4, nombre(t, g.unite), "graduation", "end"))
    parties.append(f'<line class="axe" x1="{gauche}" y1="{base}" x2="{LARGEUR - droite}" y2="{base}"/>')
    pas_libelle = max(1, ceil(n / 12))  # au plus 12 libellés sous l'axe
    for i, categorie in enumerate(g.categories):
        centre = gauche + bande * (i + 0.5)
        if i % pas_libelle == 0:
            parties.append(_texte(centre, base + 18, categorie, "libelle-axe"))
        if g.empile:
            largeur = min(44, bande * 0.62)
            y = base
            for s in g.series:
                v = s.valeurs[i]
                if not v:
                    continue
                h = v / haut * hauteur_trace
                y -= h
                parties.append(
                    _rect(
                        centre - largeur / 2,
                        y,
                        largeur,
                        max(h - ECART, min(h, 1)),
                        f"serie-{s.rang}",
                        _info(g, i, s, v),
                    )
                )
            total = sum(s.valeurs[i] for s in g.series)
            if total and (len(g.series) == 1 or g.avec_total):
                parties.append(_texte(centre, y - 5, nombre(total, g.unite), "valeur"))
        else:
            k_series = len(g.series)
            groupe = min(bande * 0.8, 24 * k_series)
            largeur = groupe / k_series
            for k, s in enumerate(g.series):
                v = s.valeurs[i]
                x = centre - groupe / 2 + k * largeur
                h = v / haut * hauteur_trace
                parties.append(_rect(x, base - h, largeur - ECART, h, f"serie-{s.rang}", _info(g, i, s, v)))
                if v and largeur >= 18:
                    parties.append(_texte(x + (largeur - ECART) / 2, base - h - 5, nombre(v), "valeur"))
    return hauteur, "".join(parties)


def _horizontal(g: Graphique, graduation, haut) -> tuple[int, str]:
    gauche, droite, dessus, ligne, epaisseur = 150, 56, 8, 32, 20
    n = len(g.categories)
    base = dessus + n * ligne
    hauteur = base + 28
    largeur_trace = LARGEUR - gauche - droite
    parties = []
    for t in graduation:
        x = gauche + t / haut * largeur_trace
        parties.append(f'<line class="grille" x1="{x:.1f}" y1="{dessus}" x2="{x:.1f}" y2="{base}"/>')
        parties.append(_texte(x, base + 18, nombre(t, g.unite), "graduation"))
    parties.append(f'<line class="axe" x1="{gauche}" y1="{dessus}" x2="{gauche}" y2="{base}"/>')
    for i, categorie in enumerate(g.categories):
        y = dessus + i * ligne + (ligne - epaisseur) / 2
        parties.append(_texte(gauche - 8, y + epaisseur / 2 + 4, categorie, "libelle-axe", "end"))
        x = gauche
        for s in g.series:
            v = s.valeurs[i]
            if not v:
                continue
            longueur = v / haut * largeur_trace
            parties.append(_rect(x, y, longueur - ECART, epaisseur, f"serie-{s.rang}", _info(g, i, s, v)))
            x += longueur
        total = sum(s.valeurs[i] for s in g.series)
        parties.append(_texte(x + 6, y + epaisseur / 2 + 4, nombre(total, g.unite), "valeur", "start"))
    return hauteur, "".join(parties)
