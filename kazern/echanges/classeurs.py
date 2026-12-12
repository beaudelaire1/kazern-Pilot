"""Lecture et écriture des classeurs Excel (openpyxl), communes à tous les imports et exports."""

from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO

from django.core.exceptions import ValidationError
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

TAILLE_MAX = 5 * 1024 * 1024
LIGNES_MAX = 5000
ROUGE = "B3121F"


@dataclass(frozen=True)
class Colonne:
    cle: str
    libelle: str
    obligatoire: bool = False
    aide: str = ""
    exemple: object = ""


def _entete(feuille, libelles):
    feuille.append(list(libelles))
    for cellule in feuille[1]:
        cellule.font = Font(bold=True, color="FFFFFF")
        cellule.fill = PatternFill("solid", fgColor=ROUGE)
        cellule.alignment = Alignment(vertical="center")
    feuille.freeze_panes = "A2"


def _largeurs(feuille):
    for i, colonne in enumerate(feuille.columns, start=1):
        largeur = max((len(str(c.value)) for c in colonne if c.value is not None), default=8)
        feuille.column_dimensions[get_column_letter(i)].width = min(max(10, largeur + 2), 60)


def ecrire(titre: str, entetes, lignes, *, notes=None) -> bytes:
    """Classeur d'une feuille : en-tête figé et coloré, dates au format français, largeurs ajustées."""
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = titre[:31]
    _entete(feuille, entetes)
    for ligne in lignes:
        feuille.append([_valeur(v) for v in ligne])
    for rangee in feuille.iter_rows(min_row=2):
        for cellule in rangee:
            if isinstance(cellule.value, datetime):
                cellule.number_format = "DD/MM/YYYY HH:MM"
            elif isinstance(cellule.value, date):
                cellule.number_format = "DD/MM/YYYY"
    feuille.auto_filter.ref = feuille.dimensions
    _largeurs(feuille)
    if notes:
        aide = classeur.create_sheet("Notice")
        for note in notes:
            aide.append(list(note) if isinstance(note, (list, tuple)) else [note])
        _largeurs(aide)
    sortie = BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


def _valeur(v):
    if isinstance(v, datetime) and v.tzinfo is not None:
        from django.utils import timezone

        return timezone.localtime(v).replace(tzinfo=None)
    return v


def modele(titre: str, colonnes: list[Colonne], notice: list[str]) -> bytes:
    """Modèle à remplir : en-têtes, une ligne d'exemple, et une feuille « Notice » colonne par colonne."""
    notes = [*([n] for n in notice), [], ["Colonne", "Obligatoire", "Explication", "Exemple"]]
    notes += [[c.libelle, "oui" if c.obligatoire else "non", c.aide, c.exemple] for c in colonnes]
    return ecrire(titre, [c.libelle for c in colonnes], [[c.exemple for c in colonnes]], notes=notes)


def _normaliser(texte) -> str:
    import unicodedata

    texte = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return "".join(ch for ch in texte.lower() if ch.isalnum())


def lire(contenu: bytes, colonnes: list[Colonne]) -> list[tuple[int, dict]]:
    """Lignes du premier onglet, rapprochées des colonnes attendues par leur en-tête (casse et accents ignorés)."""
    if len(contenu) > TAILLE_MAX:
        raise ValidationError("Fichier trop lourd : 5 Mo au plus.")
    try:
        classeur = load_workbook(BytesIO(contenu), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lève des erreurs variées sur un fichier qui n'est pas un .xlsx
        raise ValidationError("Ce fichier n'est pas un classeur Excel (.xlsx) lisible.") from exc
    feuille = classeur.worksheets[0]
    rangees = feuille.iter_rows(values_only=True)
    entetes = next(rangees, None)
    if not entetes:
        raise ValidationError("Le classeur est vide.")
    par_libelle = {}
    for colonne in colonnes:
        par_libelle[_normaliser(colonne.libelle)] = colonne.cle
        par_libelle[_normaliser(colonne.cle)] = colonne.cle
    index = {}
    for i, entete in enumerate(entetes):
        cle = par_libelle.get(_normaliser(entete))
        if cle and cle not in index.values():
            index[i] = cle
    manquantes = [c.libelle for c in colonnes if c.obligatoire and c.cle not in index.values()]
    if manquantes:
        raise ValidationError(f"Colonnes obligatoires absentes : {', '.join(manquantes)}. Partez du modèle.")
    lignes = []
    for numero, rangee in enumerate(rangees, start=2):
        valeurs = {cle: rangee[i] if i < len(rangee) else None for i, cle in index.items()}
        if all(v in (None, "") for v in valeurs.values()):
            continue
        lignes.append((numero, {k: v.strip() if isinstance(v, str) else v for k, v in valeurs.items()}))
        if len(lignes) > LIGNES_MAX:
            raise ValidationError(f"Trop de lignes : {LIGNES_MAX} au plus par fichier.")
    classeur.close()
    return lignes


def en_date(valeur, libelle: str) -> date | None:
    """Date d'une cellule : date Excel, ou texte JJ/MM/AAAA ou AAAA-MM-JJ."""
    if valeur in (None, ""):
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()
    for format_ in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(texte, format_).date()
        except ValueError:
            continue
    raise ValueError(f"{libelle} : date illisible « {texte} » (attendu JJ/MM/AAAA)")


def en_texte(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur).strip()
