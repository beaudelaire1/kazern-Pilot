"""Texte riche des documents : liste blanche de balises, tout le reste est retiré.

Le texte vient de l'éditeur du navigateur (ou d'un simple champ texte sans JavaScript) : on ne garde
que la mise en forme utile à un document administratif, sans attribut, sans style, sans script.
Le résultat est sûr à afficher tel quel, à l'écran comme dans le PDF.
"""

import re
from html import escape
from html.parser import HTMLParser

# Balise reçue → balise conservée (les titres de premier niveau sont réservés à l'en-tête du document).
BALISES = {
    "p": "p",
    "div": "p",
    "strong": "strong",
    "b": "strong",
    "em": "em",
    "i": "em",
    "u": "u",
    "s": "s",
    "ul": "ul",
    "ol": "ol",
    "li": "li",
    "h1": "h3",
    "h2": "h3",
    "h3": "h3",
    "h4": "h4",
    "blockquote": "blockquote",
}
VIDES = {"br"}
# Contenu jeté avec la balise (et non seulement la balise).
ECARTES = {"script", "style", "iframe", "object", "embed", "template", "noscript", "svg", "math", "head", "title"}


class _Nettoyeur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sortie: list[str] = []
        self.ouvertes: list[str] = []
        self.ecarte = 0

    def handle_starttag(self, tag, attrs):
        if tag in ECARTES:
            self.ecarte += 1
            return
        if self.ecarte:
            return
        if tag in VIDES:
            self.sortie.append("<br>")
        elif tag in BALISES:
            balise = BALISES[tag]
            if balise in ("li", "p") and self.ouvertes and self.ouvertes[-1] == balise:
                self.sortie.append(f"</{self.ouvertes.pop()}>")  # <li> ou <p> implicitement refermé
            if balise == "li" and not any(b in ("ul", "ol") for b in self.ouvertes):
                self.ouvertes.append("ul")
                self.sortie.append("<ul>")
            self.ouvertes.append(balise)
            self.sortie.append(f"<{balise}>")

    def handle_startendtag(self, tag, attrs):
        if tag in VIDES and not self.ecarte:
            self.sortie.append("<br>")

    def handle_endtag(self, tag):
        if tag in ECARTES:
            self.ecarte = max(0, self.ecarte - 1)
            return
        if self.ecarte or tag not in BALISES:
            return
        balise = BALISES[tag]
        if balise not in self.ouvertes:
            return
        # Referme aussi ce qui est resté ouvert à l'intérieur (HTML mal formé).
        while self.ouvertes:
            ouverte = self.ouvertes.pop()
            self.sortie.append(f"</{ouverte}>")
            if ouverte == balise:
                break

    def handle_data(self, data):
        if not self.ecarte:
            self.sortie.append(escape(data, quote=False))

    def resultat(self) -> str:
        while self.ouvertes:
            self.sortie.append(f"</{self.ouvertes.pop()}>")
        return "".join(self.sortie)


_BALISE = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
_PUCE = re.compile(r"^\s*[-•*]\s+")


def texte_vers_html(texte: str) -> str:
    """Texte brut (trame, saisie sans JavaScript) → paragraphes, listes à puces et retours à la ligne."""
    blocs = []
    for paragraphe in re.split(r"\n\s*\n", texte.replace("\r\n", "\n").strip()):
        lignes = [ligne for ligne in paragraphe.split("\n") if ligne.strip()]
        if not lignes:
            continue
        puces = [ligne for ligne in lignes if _PUCE.match(ligne)]
        if puces and len(puces) == len(lignes):
            items = "".join(f"<li>{escape(_PUCE.sub('', ligne).strip(), quote=False)}</li>" for ligne in lignes)
            blocs.append(f"<ul>{items}</ul>")
        elif puces and lignes[0] not in puces and len(puces) == len(lignes) - 1:
            items = "".join(f"<li>{escape(_PUCE.sub('', ligne).strip(), quote=False)}</li>" for ligne in lignes[1:])
            blocs.append(f"<p>{escape(lignes[0].strip(), quote=False)}</p><ul>{items}</ul>")
        else:
            blocs.append("<p>" + "<br>".join(escape(ligne.strip(), quote=False) for ligne in lignes) + "</p>")
    return "".join(blocs)


def nettoyer(contenu: str) -> str:
    """Texte riche sûr : balises de la liste blanche, sans aucun attribut. Le texte brut est mis en forme."""
    contenu = (contenu or "").strip()
    if not contenu:
        return ""
    if not _BALISE.search(contenu):
        return texte_vers_html(contenu)
    nettoyeur = _Nettoyeur()
    nettoyeur.feed(contenu)
    nettoyeur.close()
    html = nettoyeur.resultat()
    # Paragraphes vides laissés par l'éditeur.
    html = re.sub(r"<p>(\s|<br>)*</p>", "", html)
    return html.strip()


def est_vide(html: str) -> bool:
    return not re.sub(r"<[^>]+>|\s|&nbsp;", "", html or "")
