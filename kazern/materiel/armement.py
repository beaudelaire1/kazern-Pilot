"""Armement type d'un type d'engin, et son application aux engins de ce type.

- L'armement type est l'arborescence du TYPE (emplacements, matériel, points de contrôle), partagée
  par tous les engins du type qui n'ont pas d'arborescence propre : il s'applique donc par défaut.
- Surcharge : un engin peut recevoir une copie de l'armement type (`personnaliser`), modifiable
  ensuite pour lui seul. Chaque copie garde le lien `origine` vers la ligne du type.
- « Appliquer aux engins du type » : pour chaque engin surchargé, le différentiel (ajouts, changements,
  retraits) est montré avant d'être appliqué ; les lignes propres à l'engin (sans origine) sont gardées.
- Import des fiches d'armement réelles (JSON) : idempotent, il ne crée que ce qui manque et ne
  modifie jamais ce qui a été saisi ou corrigé depuis.
Chaque changement est journalisé.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser

from .models import Compartiment, Engin, MaterielAttendu, PartieArmement, StatutEngin, TypeEngin

FICHIER_MATOURY = Path(__file__).resolve().parent / "donnees" / "armement_type_matoury.json"
# Codes des fiches rattachés à un type existant du même engin (décision D10, plan.md).
ALIAS_TYPES = {"FPT SR": "FPT", "CCFM": "CCF"}
LIBELLES_TYPES = {
    "VSAV": "Véhicule de secours et d'assistance aux victimes",
    "VSAV HR": "Véhicule de secours et d'assistance aux victimes hors route",
    "FPT SR": "Fourgon pompe-tonne secours routier",
    "CCFM": "Camion-citerne feux de forêts moyen",
    "VID": "Véhicule d'interventions diverses",
}
CHAMPS_ATTENDU = ("libelle", "nature", "quantite", "pression_min", "carburant_min", "peremption")


def _journal(par, objet, action=EvenementAudit.Action.MODIFICATION, **apres):
    journaliser(action, acteur=par, objet=objet, apres=apres or None)


# --- Import des fiches d'armement -------------------------------------------------------------------


@dataclass
class BilanImport:
    types_crees: list[str] = field(default_factory=list)
    rattachements: dict[str, str] = field(default_factory=dict)
    emplacements: int = 0
    lignes: int = 0

    def __str__(self):
        return (
            f"{self.emplacements} emplacement(s) et {self.lignes} ligne(s) ajoutés"
            + (f" ; types créés : {', '.join(self.types_crees)}" if self.types_crees else "")
            + (
                " ; fiches rattachées : " + ", ".join(f"{k} rattachée à {v}" for k, v in self.rattachements.items())
                if self.rattachements
                else ""
            )
        )


def lire_fichier(chemin: Path = FICHIER_MATOURY) -> dict:
    donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    if not isinstance(donnees.get("types"), list):
        raise ValidationError("Fichier d'armement invalide : la liste « types » manque.")
    return donnees


def type_pour(sdis, code: str, bilan: BilanImport) -> TypeEngin:
    """Le type du code de la fiche, sinon le type existant qu'il désigne (alias), sinon un nouveau type."""
    existant = TypeEngin.objects.filter(sdis=sdis, code=code).first()
    if existant is not None:
        return existant
    alias = ALIAS_TYPES.get(code)
    if alias:
        rattache = TypeEngin.objects.filter(sdis=sdis, code=alias).first()
        if rattache is not None:
            bilan.rattachements[code] = alias
            return rattache
    bilan.types_crees.append(code)
    return TypeEngin.objects.create(sdis=sdis, code=code, libelle=LIBELLES_TYPES.get(code, code))


def _suivant_ordre(queryset) -> int:
    return max(queryset.values_list("ordre", flat=True), default=0) + 1


def _importer_emplacement(type_engin, donnees: dict, partie: str, parent, bilan: BilanImport) -> None:
    libelle = donnees["emplacement"].strip()[:100]
    voisins = Compartiment.objects.filter(type_engin=type_engin, engin=None, parent=parent)
    compartiment = voisins.filter(libelle=libelle).first()
    if compartiment is None:
        compartiment = Compartiment.objects.create(
            type_engin=type_engin,
            parent=parent,
            libelle=libelle,
            partie=partie,
            couleur=(donnees.get("couleur") or "")[:20],
            ordre=_suivant_ordre(voisins),
        )
        bilan.emplacements += 1
    existants = set(compartiment.attendus.values_list("libelle", flat=True))
    lignes = [
        (MaterielAttendu.Nature.MATERIEL, a["designation"], int(a["quantite"])) for a in donnees.get("articles", [])
    ] + [(MaterielAttendu.Nature.CONTROLE, nom, 1) for nom in donnees.get("controles", [])]
    ordre = _suivant_ordre(compartiment.attendus.all())
    for nature, designation, quantite in lignes:
        designation = designation.strip()[:150]
        if not designation or designation in existants:
            continue
        MaterielAttendu.objects.create(
            compartiment=compartiment, nature=nature, libelle=designation, quantite=quantite, ordre=ordre
        )
        existants.add(designation)
        ordre += 1
        bilan.lignes += 1
    for enfant in donnees.get("contenants", []):
        _importer_emplacement(type_engin, enfant, partie, compartiment, bilan)


@transaction.atomic
def importer(sdis, donnees: dict, par=None) -> BilanImport:
    """Charge les fiches d'armement : types, emplacements, matériel et contrôles. Sans doublon, rejouable."""
    bilan = BilanImport()
    for fiche in donnees["types"]:
        type_engin = type_pour(sdis, fiche["type"], bilan)
        avant = (bilan.emplacements, bilan.lignes)
        for partie in (PartieArmement.CONDUCTEUR, PartieArmement.EQUIPIER):
            for emplacement in fiche.get("parties", {}).get(partie, []):
                _importer_emplacement(type_engin, emplacement, partie, None, bilan)
        if (bilan.emplacements, bilan.lignes) != avant:
            journaliser(
                EvenementAudit.Action.CREATION,
                acteur=par,
                objet=type_engin,
                apres={"import_armement": fiche.get("fiche", fiche["type"])},
            )
    return bilan


# --- Surcharge par engin ------------------------------------------------------------------------------


def a_une_surcharge(engin: Engin) -> bool:
    return Compartiment.objects.filter(engin=engin, actif=True).exists()


@transaction.atomic
def personnaliser(engin: Engin, par) -> int:
    """Copie l'armement du type sur l'engin, qui peut ensuite être modifié pour lui seul."""
    if a_une_surcharge(engin):
        raise ValidationError("Cet engin a déjà son armement propre.")
    copies: dict[int, Compartiment] = {}
    sources = list(Compartiment.objects.filter(type_engin=engin.type, actif=True).order_by("parent_id", "ordre", "pk"))
    restants = sources[:]
    while restants:  # parents d'abord, quel que soit l'ordre des identifiants
        suivants = []
        for c in restants:
            if c.parent_id and c.parent_id not in copies:
                suivants.append(c)
                continue
            copies[c.pk] = Compartiment.objects.create(
                engin=engin,
                parent=copies.get(c.parent_id),
                libelle=c.libelle,
                partie=c.partie,
                couleur=c.couleur,
                ordre=c.ordre,
                photo_id=c.photo_id,
                origine=c,
            )
        if len(suivants) == len(restants):  # parent archivé : la branche n'est pas copiée
            break
        restants = suivants
    for a in MaterielAttendu.objects.filter(compartiment_id__in=copies, actif=True):
        MaterielAttendu.objects.create(
            compartiment=copies[a.compartiment_id],
            article_id=a.article_id,
            photo_id=a.photo_id,
            ordre=a.ordre,
            origine=a,
            **{champ: getattr(a, champ) for champ in CHAMPS_ATTENDU},
        )
    _journal(par, engin, EvenementAudit.Action.CREATION, armement_propre=len(copies))
    return len(copies)


# --- Différentiel et application aux engins du type ---------------------------------------------------


@dataclass
class Changement:
    genre: str  # ajout, modification, retrait
    chemin: str
    libelle: str
    detail: str = ""


@dataclass
class Differentiel:
    engin: Engin
    surcharge: bool
    changements: list[Changement] = field(default_factory=list)

    @property
    def a_appliquer(self) -> bool:
        return self.surcharge and bool(self.changements)

    def compte(self, genre: str) -> int:
        return sum(1 for c in self.changements if c.genre == genre)

    @property
    def resume(self) -> str:
        return " · ".join(
            f"{self.compte(genre)} {libelle}{'s' if self.compte(genre) > 1 else ''}"
            for genre, libelle in (("ajout", "ajout"), ("modification", "modification"), ("retrait", "retrait"))
        )


def _chemins(compartiments: dict[int, Compartiment]) -> dict[int, str]:
    chemins = {}

    def chemin(c):
        if c.pk not in chemins:
            parent = compartiments.get(c.parent_id)
            chemins[c.pk] = f"{chemin(parent)} › {c.libelle}" if parent else c.libelle
        return chemins[c.pk]

    for c in compartiments.values():
        chemin(c)
    return chemins


def _decrire(a: MaterielAttendu) -> str:
    if a.nature == MaterielAttendu.Nature.CONTROLE:
        return "point de contrôle"
    morceaux = [f"quantité {a.quantite}"]
    if a.pression_min is not None:
        morceaux.append(f"pression ≥ {a.pression_min} bar")
    if a.carburant_min is not None:
        morceaux.append(f"carburant ≥ {a.carburant_min} %")
    if a.peremption:
        morceaux.append("péremption")
    return ", ".join(morceaux)


def _lire(filtre) -> tuple[dict[int, Compartiment], list[MaterielAttendu]]:
    compartiments = {c.pk: c for c in Compartiment.objects.filter(**filtre)}
    attendus = list(MaterielAttendu.objects.filter(compartiment_id__in=compartiments))
    return compartiments, attendus


def differentiel(type_engin: TypeEngin, engin: Engin, *, _type=None) -> Differentiel:
    """Ce que l'application de l'armement type changerait sur l'engin (rien s'il suit déjà le type)."""
    resultat = Differentiel(engin=engin, surcharge=a_une_surcharge(engin))
    if not resultat.surcharge:
        return resultat
    t_comp, t_att = _type or _lire({"type_engin": type_engin, "engin": None})
    e_comp, e_att = _lire({"engin": engin})
    t_chemins, e_chemins = _chemins(t_comp), _chemins(e_comp)
    copies_comp = {c.origine_id: c for c in e_comp.values() if c.origine_id}
    copies_att = {a.origine_id: a for a in e_att if a.origine_id}
    for c in t_comp.values():
        copie = copies_comp.get(c.pk)
        if c.actif and (copie is None or not copie.actif):
            resultat.changements.append(Changement("ajout", t_chemins[c.pk], "emplacement"))
        elif copie is not None and copie.actif and not c.actif:
            resultat.changements.append(Changement("retrait", e_chemins[copie.pk], "emplacement"))
        elif copie is not None and copie.actif and (copie.libelle, copie.partie) != (c.libelle, c.partie):
            resultat.changements.append(
                Changement("modification", e_chemins[copie.pk], "emplacement", f"devient « {t_chemins[c.pk]} »")
            )
    for a in t_att:
        compartiment_actif = t_comp[a.compartiment_id].actif
        copie = copies_att.get(a.pk)
        chemin = t_chemins[a.compartiment_id]
        if a.actif and compartiment_actif and (copie is None or not copie.actif):
            resultat.changements.append(Changement("ajout", chemin, a.nom, _decrire(a)))
        elif copie is not None and copie.actif and not (a.actif and compartiment_actif):
            resultat.changements.append(Changement("retrait", e_chemins[copie.compartiment_id], copie.nom))
        elif copie is not None and copie.actif:
            ecarts = [champ for champ in (*CHAMPS_ATTENDU, "article_id") if getattr(copie, champ) != getattr(a, champ)]
            if ecarts:
                resultat.changements.append(
                    Changement(
                        "modification",
                        e_chemins[copie.compartiment_id],
                        copie.nom,
                        f"{_decrire(copie)} → {_decrire(a)}",
                    )
                )
    return resultat


def differentiels(type_engin: TypeEngin, cis_ids) -> list[Differentiel]:
    """Un différentiel par engin non réformé du type, dans les centres donnés (armement type lu une fois)."""
    lecture = _lire({"type_engin": type_engin, "engin": None})
    engins = (
        Engin.objects.filter(type=type_engin, cis_id__in=cis_ids)
        .exclude(statut=StatutEngin.REFORME)
        .select_related("cis")
        .order_by("indicatif")
    )
    return [differentiel(type_engin, e, _type=lecture) for e in engins]


@transaction.atomic
def appliquer(type_engin: TypeEngin, engin: Engin, par) -> int:
    """Aligne l'armement propre de l'engin sur l'armement type ; garde les lignes propres à l'engin."""
    if engin.type_id != type_engin.pk:
        raise ValidationError("Cet engin n'est pas de ce type.")
    if not a_une_surcharge(engin):
        return 0  # il suit déjà l'armement type
    t_comp, t_att = _lire({"type_engin": type_engin, "engin": None})
    e_comp, e_att = _lire({"engin": engin})
    copies_comp = {c.origine_id: c for c in e_comp.values() if c.origine_id}
    changements = 0
    restants = sorted(t_comp.values(), key=lambda c: (c.parent_id or 0, c.ordre, c.pk))
    while restants:
        suivants = []
        for c in restants:
            if c.parent_id and c.parent_id not in copies_comp:
                suivants.append(c)
                continue
            parent = copies_comp.get(c.parent_id)
            copie = copies_comp.get(c.pk)
            if copie is None:
                if not c.actif:
                    continue
                copies_comp[c.pk] = Compartiment.objects.create(
                    engin=engin,
                    parent=parent,
                    libelle=c.libelle,
                    partie=c.partie,
                    couleur=c.couleur,
                    ordre=c.ordre,
                    photo_id=c.photo_id,
                    origine=c,
                )
                changements += 1
                continue
            valeurs = {"libelle": c.libelle, "partie": c.partie, "couleur": c.couleur, "actif": c.actif}
            if any(getattr(copie, k) != v for k, v in valeurs.items()):
                for k, v in valeurs.items():
                    setattr(copie, k, v)
                copie.save(update_fields=list(valeurs))
                changements += 1
        if len(suivants) == len(restants):
            break
        restants = suivants
    copies_att = {a.origine_id: a for a in e_att if a.origine_id}
    for a in t_att:
        cible = copies_comp.get(a.compartiment_id)
        actif = a.actif and t_comp[a.compartiment_id].actif
        copie = copies_att.get(a.pk)
        valeurs = {champ: getattr(a, champ) for champ in CHAMPS_ATTENDU}
        valeurs["article_id"] = a.article_id
        if copie is None:
            if actif and cible is not None:
                MaterielAttendu.objects.create(
                    compartiment=cible, ordre=a.ordre, origine=a, photo_id=a.photo_id, **valeurs
                )
                changements += 1
            continue
        valeurs["actif"] = actif
        if any(getattr(copie, k) != v for k, v in valeurs.items()):
            for k, v in valeurs.items():
                setattr(copie, k, v)
            copie.save(update_fields=list(valeurs))
            changements += 1
    _journal(par, engin, armement_applique=type_engin.code, changements=changements)
    return changements
