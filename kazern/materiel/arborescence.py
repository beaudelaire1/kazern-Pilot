"""Arborescence du matériel d'un type d'engin ou d'un engin (P4).

- Emplacements imbriqués et ordonnés : ajout, renommage, déplacement (monter, descendre,
  changer de parent sans créer de boucle), archivage avec les sous-emplacements.
- Matériel attendu par emplacement : quantité, pression minimale, carburant minimal, péremption.
- Photos privées : image vérifiée par son contenu, recompressée en JPEG, sans métadonnées.
- La fiche de vérification se génère depuis l'arborescence (brouillon d'un gabarit, à publier).
Chaque changement est journalisé.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q
from PIL import Image, ImageOps, UnidentifiedImageError

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role

from .models import Compartiment, Engin, MaterielAttendu, PartieArmement, PhotoMateriel, TypeEngin

# P4.5 : chef de centre et adjoint, formateur, référent matériel (et l'administrateur fonctionnel).
ROLES_ARBORESCENCE = (Role.CHEF_CENTRE, Role.REFERENT_FORMATION, Role.REFERENT_MATERIEL, Role.ADMINISTRATEUR)
TAILLE_MAX_PHOTO = 8 * 1024 * 1024
COTE_MAX = 1280
FORMATS = {"JPEG", "PNG", "WEBP"}


def _journal(par, objet, action=EvenementAudit.Action.MODIFICATION, **apres):
    journaliser(action, acteur=par, objet=objet, apres=apres or None)


def _filtre(proprietaire) -> dict:
    if isinstance(proprietaire, Engin):
        return {"engin": proprietaire, "type_engin": None}
    if isinstance(proprietaire, TypeEngin):
        return {"type_engin": proprietaire, "engin": None}
    raise ValidationError("Propriétaire inconnu.")


# --- Lecture --------------------------------------------------------------------------------------


@dataclass
class Noeud:
    compartiment: Compartiment
    niveau: int
    chemin: str
    attendus: list = field(default_factory=list)
    enfants: list = field(default_factory=list)


def arbre(proprietaire, avec_archives: bool = False) -> list[Noeud]:
    """Racines de l'arborescence, chaque nœud avec ses attendus et ses enfants ordonnés (2 requêtes)."""
    compartiments = Compartiment.objects.filter(**_filtre(proprietaire))
    if not avec_archives:
        compartiments = compartiments.filter(actif=True)
    compartiments = list(
        compartiments.only(
            "id", "parent_id", "libelle", "ordre", "actif", "photo_id", "partie", "couleur", "origine_id"
        )
    )
    attendus = MaterielAttendu.objects.filter(compartiment__in=compartiments).select_related("article")
    if not avec_archives:
        attendus = attendus.filter(actif=True)
    par_compartiment = {}
    for a in attendus:
        par_compartiment.setdefault(a.compartiment_id, []).append(a)
    par_parent = {}
    for c in compartiments:
        par_parent.setdefault(c.parent_id, []).append(c)

    def construire(parent_id, niveau, prefixe):
        noeuds = []
        for c in sorted(par_parent.get(parent_id, []), key=lambda x: (x.ordre, x.pk)):
            chemin = f"{prefixe} › {c.libelle}" if prefixe else c.libelle
            noeud = Noeud(c, niveau, chemin, par_compartiment.get(c.pk, []))
            noeud.enfants = construire(c.pk, niveau + 1, chemin)
            noeuds.append(noeud)
        return noeuds

    return construire(None, 0, "")


def aplatir(noeuds: list[Noeud]) -> list[Noeud]:
    resultat = []
    for n in noeuds:
        resultat.append(n)
        resultat.extend(aplatir(n.enfants))
    return resultat


def arborescence_effective(engin: Engin):
    """L'arborescence propre à l'engin si elle existe, sinon celle de son type."""
    if Compartiment.objects.filter(engin=engin, actif=True).exists():
        return engin
    return engin.type


@dataclass
class ResumeArmement:
    """Matériel attendu d'un engin, tel que les fiches d'armement le fixent (RF-34)."""

    propre: bool  # True : armement personnalisé de l'engin ; False : armement de son type
    emplacements: list[tuple[str, str, int]]  # (libellé, partie, nombre de lignes, sous-emplacements compris)

    @property
    def lignes(self) -> int:
        return sum(n for _, _, n in self.emplacements)


def resume_armement(engin: Engin) -> ResumeArmement:
    proprietaire = arborescence_effective(engin)

    def compter(noeud: Noeud) -> int:
        return len(noeud.attendus) + sum(compter(e) for e in noeud.enfants)

    racines = arbre(proprietaire)
    return ResumeArmement(
        propre=proprietaire is engin,
        emplacements=[(n.compartiment.libelle, n.compartiment.get_partie_display(), compter(n)) for n in racines],
    )


# --- Emplacements ---------------------------------------------------------------------------------


def _suivant(**filtre) -> int:
    return (Compartiment.objects.filter(**filtre).aggregate(m=Max("ordre"))["m"] or 0) + 1


@transaction.atomic
def ajouter_compartiment(
    proprietaire, libelle: str, par, parent: Compartiment | None = None, partie: str = PartieArmement.EQUIPIER
) -> Compartiment:
    libelle = libelle.strip()[:100]
    if not libelle:
        raise ValidationError("Nommez l'emplacement.")
    filtre = _filtre(proprietaire)
    if parent is not None and parent.proprietaire != proprietaire:
        raise ValidationError("Cet emplacement parent appartient à un autre engin.")
    if partie not in PartieArmement.values:
        raise ValidationError("Partie de vérification inconnue.")
    c = Compartiment.objects.create(
        **filtre,
        parent=parent,
        libelle=libelle,
        partie=parent.partie if parent is not None else partie,  # un sous-emplacement suit son parent
        ordre=_suivant(**filtre, parent=parent),
    )
    _journal(par, c, EvenementAudit.Action.CREATION, libelle=libelle, parent=parent.pk if parent else None)
    return c


def renommer(compartiment: Compartiment, libelle: str, par) -> None:
    libelle = libelle.strip()[:100]
    if not libelle:
        raise ValidationError("Nommez l'emplacement.")
    avant = compartiment.libelle
    compartiment.libelle = libelle
    compartiment.save(update_fields=["libelle"])
    _journal(par, compartiment, libelle=libelle, ancien=avant)


@transaction.atomic
def changer_partie(compartiment: Compartiment, partie: str, par) -> int:
    """Rattache un emplacement principal et tous ses sous-emplacements à la partie conducteur ou équipier."""
    if partie not in PartieArmement.values:
        raise ValidationError("Partie de vérification inconnue.")
    if compartiment.parent_id:
        raise ValidationError("La partie se choisit sur l'emplacement principal ; ses sous-emplacements la suivent.")
    ids = {compartiment.pk, *descendants(compartiment)}
    n = Compartiment.objects.filter(pk__in=ids).update(partie=partie)
    _journal(par, compartiment, partie=partie)
    return n


def definir_couleur(compartiment: Compartiment, couleur: str, par) -> None:
    compartiment.couleur = (couleur or "").strip()[:20]
    compartiment.save(update_fields=["couleur"])
    _journal(par, compartiment, couleur=compartiment.couleur)


def _echanger(objets: list, objet, sens: int) -> bool:
    i = objets.index(objet)
    j = i + sens
    if not 0 <= j < len(objets):
        return False
    objets[i], objets[j] = objets[j], objets[i]
    for rang, o in enumerate(objets, start=1):
        if o.ordre != rang:
            o.ordre = rang
            o.save(update_fields=["ordre"])
    return True


@transaction.atomic
def deplacer(compartiment: Compartiment, sens: int, par) -> None:
    """Monte (-1) ou descend (+1) l'emplacement parmi ses voisins de même parent."""
    voisins = list(
        Compartiment.objects.select_for_update()
        .filter(**_filtre(compartiment.proprietaire), parent_id=compartiment.parent_id, actif=True)
        .order_by("ordre", "pk")
    )
    courant = next(v for v in voisins if v.pk == compartiment.pk)
    if _echanger(voisins, courant, sens):
        _journal(par, compartiment, deplacement=sens)


def descendants(compartiment: Compartiment) -> set[int]:
    tous = dict(Compartiment.objects.filter(**_filtre(compartiment.proprietaire)).values_list("pk", "parent_id"))
    resultat, a_voir = set(), [compartiment.pk]
    while a_voir:
        courant = a_voir.pop()
        for pk, parent_id in tous.items():
            if parent_id == courant and pk not in resultat:
                resultat.add(pk)
                a_voir.append(pk)
    return resultat


@transaction.atomic
def changer_parent(compartiment: Compartiment, parent: Compartiment | None, par) -> None:
    if parent is not None:
        if parent.proprietaire != compartiment.proprietaire:
            raise ValidationError("Le nouvel emplacement parent appartient à un autre engin.")
        if parent.pk == compartiment.pk or parent.pk in descendants(compartiment):
            raise ValidationError(
                "Un emplacement ne peut pas être rangé dans lui-même ou dans un de ses sous-emplacements."
            )
    ancien = compartiment.parent_id
    compartiment.parent = parent
    compartiment.ordre = _suivant(**_filtre(compartiment.proprietaire), parent=parent)
    compartiment.save(update_fields=["parent", "ordre"])
    if parent is not None and parent.partie != compartiment.partie:
        Compartiment.objects.filter(pk__in={compartiment.pk, *descendants(compartiment)}).update(partie=parent.partie)
    _journal(par, compartiment, parent=parent.pk if parent else None, ancien_parent=ancien)


@transaction.atomic
def archiver(compartiment: Compartiment, par) -> int:
    """Archive l'emplacement et ses sous-emplacements (rien n'est effacé : l'historique des fiches reste lisible)."""
    ids = {compartiment.pk, *descendants(compartiment)}
    n = Compartiment.objects.filter(pk__in=ids, actif=True).update(actif=False)
    _journal(par, compartiment, EvenementAudit.Action.SUPPRESSION, archives=sorted(ids))
    return n


@transaction.atomic
def restaurer(compartiment: Compartiment, par) -> None:
    if compartiment.parent_id and not compartiment.parent.actif:
        raise ValidationError("Restaurez d'abord l'emplacement parent.")
    compartiment.actif = True
    compartiment.save(update_fields=["actif"])
    _journal(par, compartiment, restaure=True)


# --- Matériel attendu -----------------------------------------------------------------------------


def _decimal(valeur):
    if valeur in (None, ""):
        return None
    try:
        nombre = Decimal(str(valeur).replace(",", "."))
    except ArithmeticError as exc:
        raise ValidationError("Pression invalide.") from exc
    if nombre < 0 or nombre > 999:
        raise ValidationError("Pression hors limites (0 à 999 bar).")
    return nombre.quantize(Decimal("0.1"))


def _entier(valeur, nom, minimum=0, maximum=None):
    if valeur in (None, ""):
        return None
    try:
        nombre = int(valeur)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{nom} invalide.") from exc
    if nombre < minimum or (maximum is not None and nombre > maximum):
        raise ValidationError(f"{nom} hors limites.")
    return nombre


@transaction.atomic
def enregistrer_attendu(compartiment: Compartiment, donnees: dict, par, attendu: MaterielAttendu | None = None):
    article = donnees.get("article")
    libelle = (donnees.get("libelle") or "").strip()[:150]
    nature = donnees.get("nature") or MaterielAttendu.Nature.MATERIEL
    if nature not in MaterielAttendu.Nature.values:
        raise ValidationError("Nature inconnue : matériel ou point de contrôle.")
    if not libelle and article is None:
        raise ValidationError("Choisissez un article ou nommez le matériel.")
    if nature == MaterielAttendu.Nature.CONTROLE:
        # Un point de contrôle se juge OK ou anomalie : ni quantité, ni seuil, ni péremption.
        valeurs = {
            "nature": nature,
            "article": None,
            "libelle": libelle or article.libelle,
            "quantite": 1,
            "pression_min": None,
            "carburant_min": None,
            "peremption": False,
        }
    else:
        quantite = _entier(donnees.get("quantite"), "Quantité", minimum=0)
        valeurs = {
            "nature": nature,
            "article": article,
            "libelle": libelle,
            "quantite": 1 if quantite is None else quantite,  # 0 : non doté, hors fiche
            "pression_min": _decimal(donnees.get("pression_min")),
            "carburant_min": _entier(donnees.get("carburant_min"), "Niveau de carburant", maximum=100),
            "peremption": bool(donnees.get("peremption")),
        }
    if attendu is None:
        suivant = (compartiment.attendus.aggregate(m=Max("ordre"))["m"] or 0) + 1
        attendu = MaterielAttendu.objects.create(compartiment=compartiment, ordre=suivant, **valeurs)
        _journal(par, attendu, EvenementAudit.Action.CREATION, compartiment=compartiment.pk, libelle=attendu.nom)
    else:
        for cle, valeur in valeurs.items():
            setattr(attendu, cle, valeur)
        attendu.save()
        _journal(par, attendu, libelle=attendu.nom, quantite=attendu.quantite)
    return attendu


@transaction.atomic
def deplacer_attendu(attendu: MaterielAttendu, sens: int, par) -> None:
    voisins = list(
        MaterielAttendu.objects.select_for_update()
        .filter(compartiment_id=attendu.compartiment_id, actif=True)
        .order_by("ordre", "pk")
    )
    courant = next(v for v in voisins if v.pk == attendu.pk)
    if _echanger(voisins, courant, sens):
        _journal(par, attendu, deplacement=sens)


@transaction.atomic
def changer_quantite(attendu: MaterielAttendu, quantite, par) -> MaterielAttendu:
    """Quantité attendue modifiée en ligne (P10.3) : journal avec la valeur avant et après."""
    if attendu.nature == MaterielAttendu.Nature.CONTROLE:
        raise ValidationError("Un point de contrôle n'a pas de quantité.")
    nouvelle = _entier(quantite, "Quantité", minimum=0, maximum=9999)
    if nouvelle is None:
        raise ValidationError("Indiquez une quantité (0 : non doté).")
    avant = attendu.quantite
    if nouvelle != avant:
        attendu.quantite = nouvelle
        attendu.save(update_fields=["quantite"])
        journaliser(
            EvenementAudit.Action.MODIFICATION,
            acteur=par,
            objet=attendu,
            avant={"quantite": avant},
            apres={"quantite": nouvelle, "libelle": attendu.nom},
        )
    return attendu


@transaction.atomic
def ordonner_attendus(compartiment: Compartiment, identifiants: list[int], par) -> None:
    """Nouvel ordre des lignes d'un emplacement, après un glisser-déposer (P10.3)."""
    lignes = {a.pk: a for a in compartiment.attendus.select_for_update().filter(actif=True)}
    if set(identifiants) != set(lignes):
        raise ValidationError("L'ordre reçu ne correspond pas aux lignes de l'emplacement : rechargez la page.")
    for rang, pk in enumerate(identifiants, start=1):
        if lignes[pk].ordre != rang:
            lignes[pk].ordre = rang
            lignes[pk].save(update_fields=["ordre"])
    _journal(par, compartiment, ordre=identifiants)


def journal(proprietaire, limite: int = 30) -> list[dict]:
    """Dernières modifications de l'arborescence : qui, quand, quoi, avant et après (2 requêtes)."""
    filtre = _filtre(proprietaire)
    compartiments = {
        str(pk): libelle for pk, libelle in Compartiment.objects.filter(**filtre).values_list("pk", "libelle")
    }
    attendus = {
        str(pk): (libelle or article or "", comp)
        for pk, libelle, article, comp in MaterielAttendu.objects.filter(
            **{f"compartiment__{k}": v for k, v in filtre.items()}
        ).values_list("pk", "libelle", "article__libelle", "compartiment__libelle")
    }
    evenements = (
        EvenementAudit.objects.filter(
            Q(objet_type="materiel.compartiment", objet_id__in=list(compartiments))
            | Q(objet_type="materiel.materielattendu", objet_id__in=list(attendus))
        )
        .select_related("acteur")
        .order_by("-horodatage")[:limite]
    )
    lignes = []
    for e in evenements:
        if e.objet_type == "materiel.compartiment":
            objet = compartiments.get(e.objet_id, "")
        else:
            nom, comp = attendus.get(e.objet_id, ("", ""))
            objet = f"{nom} ({comp})" if comp else nom
        avant, apres = e.avant or {}, e.apres or {}
        if "quantite" in avant:
            quoi = f"Quantité {avant['quantite']} → {apres.get('quantite')}"
        elif "ordre" in apres:
            quoi = "Lignes réordonnées"
        elif "deplacement" in apres:
            quoi = "Ligne déplacée"
        else:
            quoi = e.get_action_display()
        lignes.append({"quand": e.horodatage, "qui": e.acteur, "objet": objet, "quoi": quoi})
    return lignes


def archiver_attendu(attendu: MaterielAttendu, par) -> None:
    attendu.actif = False
    attendu.save(update_fields=["actif"])
    _journal(par, attendu, EvenementAudit.Action.SUPPRESSION, libelle=attendu.nom)


# --- Photos ---------------------------------------------------------------------------------------


def preparer_photo(fichier) -> tuple[bytes, int, int]:
    """Contrôle du contenu réel (pas de l'extension), réduction à COTE_MAX, JPEG sans métadonnées."""
    if fichier.size > TAILLE_MAX_PHOTO:
        raise ValidationError("Photo trop lourde : 8 Mo au plus.")
    try:
        image = Image.open(fichier)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Ce fichier n'est pas une image lisible.") from exc
    if image.format not in FORMATS:
        raise ValidationError("Formats acceptés : JPEG, PNG ou WebP.")
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((COTE_MAX, COTE_MAX), Image.Resampling.LANCZOS)
    sortie = BytesIO()
    Image.frombytes("RGB", image.size, image.tobytes()).save(sortie, "JPEG", quality=82, optimize=True)
    return sortie.getvalue(), image.width, image.height


@transaction.atomic
def definir_photo(objet: Compartiment | MaterielAttendu, fichier, par) -> PhotoMateriel:
    contenu, largeur, hauteur = preparer_photo(fichier)
    ancienne = objet.photo
    photo = PhotoMateriel.objects.create(contenu=contenu, largeur=largeur, hauteur=hauteur, ajoutee_par=par)
    objet.photo = photo
    objet.save(update_fields=["photo"])
    if ancienne is not None:
        ancienne.delete()
    _journal(par, objet, photo=photo.pk)
    return photo


@transaction.atomic
def retirer_photo(objet: Compartiment | MaterielAttendu, par) -> None:
    ancienne = objet.photo
    if ancienne is None:
        return
    objet.photo = None
    objet.save(update_fields=["photo"])
    ancienne.delete()
    _journal(par, objet, photo=None)


# --- Fiche de vérification générée (P4.4) ---------------------------------------------------------


def structure_depuis_arbre(proprietaire, partie: str = PartieArmement.EQUIPIER) -> dict:
    """Une section par emplacement de la partie qui contient du matériel ou des contrôles ; un point par contrôle demandé.

    Matériel : point « quantité » (plus pression, carburant, péremption s'ils sont demandés).
    Contrôle : point « état » (OK ou anomalie). Quantité 0 (non doté) : hors fiche.
    """
    sections = []
    for noeud in aplatir(arbre(proprietaire)):
        c = noeud.compartiment
        lignes = [a for a in noeud.attendus if a.nature == MaterielAttendu.Nature.CONTROLE or a.quantite > 0]
        if c.partie != partie or not lignes:
            continue
        titre = noeud.chemin + (f" ({c.couleur})" if c.couleur else "")
        section = {"id": f"c{c.pk}", "titre": titre[:80], "elements": []}
        if c.photo_id:
            section["illustration"] = c.photo_id
        for a in lignes:
            photo = {"illustration": a.photo_id} if a.photo_id else {}
            if a.nature == MaterielAttendu.Nature.CONTROLE:
                section["elements"].append({"id": f"a{a.pk}e", "type": "etat", "libelle": a.nom, **photo})
                continue
            base = {"article": a.article_id} if a.article_id else {}
            section["elements"].append(
                {"id": f"a{a.pk}q", "type": "quantite", "libelle": a.nom, "attendu": a.quantite, **base, **photo}
            )
            if a.pression_min is not None:
                section["elements"].append(
                    {
                        "id": f"a{a.pk}p",
                        "type": "valeur",
                        "libelle": f"{a.nom} — pression",
                        "min": float(a.pression_min),
                        "unite": "bar",
                        "critique": True,
                    }
                )
            if a.carburant_min is not None:
                section["elements"].append(
                    {
                        "id": f"a{a.pk}c",
                        "type": "valeur",
                        "libelle": f"{a.nom} — carburant",
                        "min": a.carburant_min,
                        "max": 100,
                        "unite": "%",
                    }
                )
            if a.peremption:
                section["elements"].append(
                    {
                        "id": f"a{a.pk}d",
                        "type": "etat",
                        "libelle": f"{a.nom} — péremption non dépassée",
                        "critique": True,
                    }
                )
        sections.append(section)
    return {"sections": sections}


NOMS_FICHES = {PartieArmement.EQUIPIER: "Matériel", PartieArmement.CONDUCTEUR: "Conducteur"}


@transaction.atomic
def generer_gabarit(proprietaire, par, partie: str = PartieArmement.EQUIPIER):
    """Crée ou met à jour le brouillon du gabarit « Matériel — … » (ou « Conducteur — … ») de ce type ou de cet engin."""
    from kazern.verifications import services as verifs
    from kazern.verifications.models import Gabarit

    structure = structure_depuis_arbre(proprietaire, partie)
    if not structure["sections"]:
        raise ValidationError("Ajoutez du matériel attendu ou un point de contrôle dans au moins un emplacement.")
    prefixe = NOMS_FICHES[partie]
    if isinstance(proprietaire, Engin):
        sdis, type_engin, cis = proprietaire.type.sdis, proprietaire.type, proprietaire.cis
        nom = f"{prefixe} — {proprietaire.indicatif}"
    else:
        sdis, type_engin, cis = proprietaire.sdis, proprietaire, None
        nom = f"{prefixe} — {proprietaire.code}"
    gabarit = Gabarit.objects.filter(sdis=sdis, nom=nom).first()
    if gabarit is None:
        gabarit = verifs.creer_gabarit(
            sdis,
            nom,
            type_engin=type_engin,
            cis=cis,
            description="Généré depuis l'armement (arborescence du matériel)",
            structure=structure,
            fonction=partie,
        )
        version = gabarit.versions.get()
    else:
        version = verifs.brouillon_modifiable(gabarit)
        version.structure = structure
        version.save()
    _journal(par, version, generation=str(proprietaire), partie=partie, sections=len(structure["sections"]))
    return version


def generer_fiches(proprietaire, par) -> list:
    """Brouillons des fiches de chaque partie qui a du contenu (conducteur, puis équipier)."""
    versions = []
    for partie in (PartieArmement.CONDUCTEUR, PartieArmement.EQUIPIER):
        if structure_depuis_arbre(proprietaire, partie)["sections"]:
            versions.append(generer_gabarit(proprietaire, par, partie))
    if not versions:
        raise ValidationError("Ajoutez du matériel attendu ou un point de contrôle dans au moins un emplacement.")
    return versions
