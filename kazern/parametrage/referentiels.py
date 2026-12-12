"""Les référentiels gérés dans le module Paramétrage.

Chaque référentiel déclare son modèle, ses champs, les rôles qui le gèrent, sa portée (un
CIS ou tout le SDIS), la façon de l'archiver et les listes déroulantes à borner au périmètre.
Les vues sont communes (kazern.parametrage.views) : liste, ajout, modification, archivage.

Archiver ne détruit rien : l'objet reste lié à l'historique (fiches, gardes, mouvements) et
cesse seulement d'être proposé. La suppression définitive n'est offerte que pour un objet
auquel aucune donnée n'est rattachée.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.utils import timezone

from kazern.competences.models import Competence
from kazern.comptes.models import Habilitation, Role
from kazern.core.formulaires import FormulaireKazern
from kazern.documents.models import Classeur
from kazern.materiel.models import (
    Article,
    DotationType,
    Emplacement,
    Engin,
    PosteArmement,
    SeuilStock,
    StatutEngin,
    TypeEngin,
)
from kazern.notifications.models import ModeleMessage
from kazern.organisation.models import CIS, Groupement
from kazern.personnel.models import Grade, MotifAbsence, TypeTitre
from kazern.personnel.selectors import agents_du_cis
from kazern.planning.models import Equipe, ModeleCreneau, ObjectifPOJ
from kazern.rh.models import ArticleTenue, DotationTenue
from kazern.verifications.forms import CHOIX_POSTES, JOURS
from kazern.verifications.models import Gabarit, Planification

R = Role
ADMIN = (R.ADMINISTRATEUR,)
MATERIEL = (R.REFERENT_MATERIEL, R.ADMINISTRATEUR)
PARC = (R.REFERENT_MATERIEL, R.CHEF_CENTRE, R.ADMINISTRATEUR)
VERIFS = (R.REFERENT_MATERIEL, R.ADMINISTRATEUR)  # le chef de centre ne conçoit pas de vérification
FORMATION = (R.ADMINISTRATEUR, R.REFERENT_FORMATION)
HABILLEMENT = (R.GESTIONNAIRE_RH, R.CHEF_CENTRE, R.ADMINISTRATEUR)
CENTRE = (R.CHEF_CENTRE, R.ADMINISTRATEUR)
RH = (R.GESTIONNAIRE_RH, R.ADMINISTRATEUR)
ROLES_CHEFS = (R.CHEF_GARDE, R.CHEF_AGRES)


@dataclass(frozen=True)
class Archivage:
    """Comment archiver : `champ` passe de `actif` à `archive` (et inversement pour restaurer)."""

    champ: str
    actif: object = True
    archive: object = False  # valeur, ou fonction sans argument (ex. date du jour)
    libelle: str = "Archiver"
    libelle_restaurer: str = "Restaurer"


@dataclass(frozen=True)
class Contexte:
    sdis: object
    cis: object | None = None


@dataclass(frozen=True)
class SousListe:
    """Éléments d'un autre référentiel rattachés à l'objet, affichés et modifiables depuis sa fiche."""

    cle: str  # référentiel des éléments
    titre: str
    champ: str  # champ des éléments qui pointe vers l'objet
    elements: Callable  # (objet) -> QuerySet


@dataclass(frozen=True)
class Referentiel:
    cle: str
    groupe: str
    libelle: str
    singulier: str
    icone: str
    modele: type
    champs: tuple[str, ...]
    roles: tuple[str, ...]
    portee: str  # "cis" | "sdis"
    colonnes: tuple[tuple[str, Callable], ...]
    perimetre: Callable  # (Contexte) -> QuerySet
    archivage: Archivage | None = None
    preparer: Callable | None = None  # (formulaire, Contexte) -> None : borne les listes au périmètre
    rattacher: Callable | None = None  # (objet, Contexte) -> None : fixe sdis / cis avant enregistrement
    aide: str = ""
    labels: dict = field(default_factory=dict)
    widgets: dict = field(default_factory=dict)
    lien: Callable | None = None  # (objet) -> (url, libellé) : écran détaillé existant
    sous_liste: SousListe | None = None  # éléments rattachés, gérés depuis la fiche (ex. postes d'un type)
    est_actif: Callable | None = None  # (objet) -> bool, quand l'archivage n'est pas une simple valeur

    def actif(self, objet) -> bool:
        if self.est_actif is not None:
            return self.est_actif(objet)
        return self.archivage is None or getattr(objet, self.archivage.champ) == self.archivage.actif


def _oui_non(valeur) -> str:
    return "Oui" if valeur else "Non"


def _dans_sdis(formulaire, ctx, **champs):
    """Borne chaque liste déroulante au SDIS (ou au CIS) du contexte, sans les objets archivés."""
    for nom, queryset in champs.items():
        if nom in formulaire.fields:
            formulaire.fields[nom].queryset = queryset


def _fixer(**valeurs):
    def rattacher(objet, ctx):
        for champ, source in valeurs.items():
            setattr(objet, champ, getattr(ctx, source))

    return rattacher


# --- Planning du centre (P5.2, P5.3) -------------------------------------------------------------


def _preparer_poj(f, ctx):
    _dans_sdis(
        f,
        ctx,
        # Types d'engins actifs que le centre possède (hors engins réformés), plus le type déjà choisi.
        type_engin=TypeEngin.objects.filter(
            Q(
                actif=True,
                pk__in=Engin.objects.filter(cis=ctx.cis).exclude(statut=StatutEngin.REFORME).values("type_id"),
            )
            | Q(pk=f.instance.type_engin_id or 0)
        ).order_by("code"),
        modele=ModeleCreneau.objects.filter(cis=ctx.cis, actif=True),
    )
    f.fields["modele"].required = False
    f.fields["modele"].empty_label = "Tous les créneaux"
    f.fields["jours"].help_text = "7 chiffres du lundi au dimanche : 1 = concerné. Ex. 0000011 pour le week-end."
    if "mois" in f.fields:
        f.fields["mois"].help_text = (
            "12 chiffres de janvier à décembre : 1 = concerné. Ex. 000000011110 pour une saison sèche d'août à "
            "novembre. Un objectif de saison complète un objectif hors saison du même type, sans le chevaucher."
        )


def _jours_valides(valeur: str) -> bool:
    return len(valeur) == 7 and set(valeur) <= {"0", "1"} and "1" in valeur


def _rattacher_poj(objet, ctx):
    from django.core.exceptions import ValidationError

    objet.cis = ctx.cis
    if not _jours_valides(objet.jours or ""):
        raise ValidationError({"jours": "7 chiffres 0 ou 1, au moins un jour concerné."})
    objet.mois = mois = objet.mois or "1" * 12  # vide : toute l'année
    if not (len(mois) == 12 and set(mois) <= {"0", "1"} and "1" in mois):
        raise ValidationError({"mois": "12 chiffres 0 ou 1, au moins un mois concerné."})
    if objet.actif and (autres := objet.chevauchements()):
        raise ValidationError(
            {
                "__all__": "Cet objectif chevauche « "
                + " », « ".join(str(o) for o in autres)
                + " » : mêmes jours et mêmes mois. Ajustez les jours ou la saison, ou suspendez l'autre objectif."
            }
        )


def _preparer_groupe(f, ctx):
    agents = agents_du_cis([ctx.cis.pk]).order_by("nom", "prenom")
    _dans_sdis(f, ctx, chef=agents, adjoint=agents, membres=agents)
    f.fields["chef"].required = False
    f.fields["adjoint"].required = False
    if "membres" in f.fields:
        f.fields["membres"].widget = forms.CheckboxSelectMultiple()
        f.fields["membres"].required = False


def _preparer_creneau_type(f, ctx):
    f.fields["jours"].help_text = "7 chiffres du lundi au dimanche : 1 = actif."
    f.fields["heure_debut"].widget = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


def _rattacher_creneau_type(objet, ctx):
    objet.cis = ctx.cis
    if not _jours_valides(objet.jours or ""):
        from django.core.exceptions import ValidationError

        raise ValidationError({"jours": "7 chiffres 0 ou 1, au moins un jour actif."})


def _preparer_chef(f, ctx):
    agents = agents_du_cis([ctx.cis.pk]).filter(utilisateur__isnull=False)
    _dans_sdis(
        f,
        ctx,
        utilisateur=get_user_model()
        .objects.filter(is_active=True, agent__in=agents)
        .order_by("last_name", "first_name"),
    )
    f.fields["role"].choices = [(r.value, r.label) for r in ROLES_CHEFS]
    f.fields["utilisateur"].label_from_instance = lambda u: u.get_full_name() or u.username


def _rattacher_chef(objet, ctx):
    objet.cis, objet.groupement, objet.sdis = ctx.cis, None, None
    if objet.role not in ROLES_CHEFS:
        from django.core.exceptions import ValidationError

        raise ValidationError({"role": "Seuls les rôles de chef de garde et de chef d'agrès se désignent ici."})


def _lien_type_engin(t):
    from django.urls import reverse

    return reverse("materiel:arborescence", args=["type", t.pk]), "Arborescence du matériel"


# --- Matériel -----------------------------------------------------------------------------------


def _preparer_engin(f, ctx):
    _dans_sdis(f, ctx, type=TypeEngin.objects.filter(sdis=ctx.sdis, actif=True))


def _preparer_poste(f, ctx):
    _dans_sdis(
        f,
        ctx,
        type_engin=TypeEngin.objects.filter(sdis=ctx.sdis),
        competences=Competence.objects.filter(sdis=ctx.sdis, active=True),
        titres=TypeTitre.objects.filter(sdis=ctx.sdis),
    )


def _preparer_emplacement(f, ctx):
    _dans_sdis(f, ctx, engin=Engin.objects.filter(cis=ctx.cis).exclude(statut=StatutEngin.REFORME))
    if "engin" in f.fields:
        f.fields["engin"].empty_label = "Dans le centre (réserve, magasin)"


def _preparer_dotation(f, ctx):
    _dans_sdis(
        f,
        ctx,
        type_engin=TypeEngin.objects.filter(sdis=ctx.sdis, actif=True),
        article=Article.objects.filter(sdis=ctx.sdis, actif=True),
    )


def _preparer_seuil(f, ctx):
    _dans_sdis(
        f,
        ctx,
        article=Article.objects.filter(sdis=ctx.sdis, actif=True),
        emplacement=Emplacement.objects.filter(cis=ctx.cis, actif=True),
    )


# --- Vérifications ------------------------------------------------------------------------------


def _preparer_gabarit(f, ctx):
    _dans_sdis(f, ctx, type_engin=TypeEngin.objects.filter(sdis=ctx.sdis, actif=True))
    if "fonction" in f.fields:
        f.fields["fonction"].choices = CHOIX_POSTES


def _rattacher_gabarit(gabarit, ctx):
    gabarit.sdis = ctx.sdis
    if not gabarit.pk:
        gabarit.cis = ctx.cis


def _preparer_planification(f, ctx):
    _dans_sdis(
        f,
        ctx,
        gabarit=Gabarit.objects.filter(Q(cis=ctx.cis) | Q(cis__isnull=True), sdis=ctx.sdis, actif=True),
        engin=Engin.objects.filter(cis=ctx.cis).exclude(statut=StatutEngin.REFORME),
    )
    f.fields["engin"].empty_label = "Tous les engins du type"
    f.fields["fonction"] = forms.ChoiceField(label="Assignée au", choices=CHOIX_POSTES, required=False)
    f.fields["jour_semaine"] = forms.TypedChoiceField(
        label="Jour (hebdomadaire)", choices=JOURS, coerce=int, required=False, empty_value=0
    )
    if f.instance.pk:
        f.fields["fonction"].initial = f.instance.fonction
        f.fields["jour_semaine"].initial = f.instance.jour_semaine


# --- Comptes ------------------------------------------------------------------------------------


def _preparer_habilitation(f, ctx):
    _dans_sdis(
        f,
        ctx,
        utilisateur=get_user_model().objects.filter(is_active=True).order_by("last_name", "username"),
        groupement=Groupement.objects.filter(sdis=ctx.sdis, actif=True),
        cis=CIS.objects.filter(groupement__sdis=ctx.sdis, actif=True),
    )
    f.fields["groupement"].required = False
    f.fields["cis"].required = False
    f.fields["groupement"].help_text = "Laissez groupement et CIS vides pour tout le SDIS."


def _rattacher_habilitation(objet, ctx):
    if objet.cis_id:
        objet.sdis, objet.groupement = None, None
    elif objet.groupement_id:
        objet.sdis, objet.cis = None, None
    else:
        objet.sdis = ctx.sdis


def _preparer_utilisateur(f, ctx):
    if "username" in f.fields:
        f.fields["username"].help_text = "Identifiant de connexion. Le mot de passe se choisit via l'invitation."


def _rattacher_utilisateur(objet, ctx):
    if not objet.pk:
        objet.set_unusable_password()


def _preparer_cis(f, ctx):
    _dans_sdis(f, ctx, groupement=Groupement.objects.filter(sdis=ctx.sdis, actif=True))


def _perimetre_habilitation(objet) -> str:
    return str(objet.cis or objet.groupement or objet.sdis)


def _lien_gabarit(g):
    from django.urls import reverse

    return reverse("verifications:concepteur", args=[g.pk]), "Ouvrir le concepteur"


def _lien_engin(e):
    from django.urls import reverse

    return reverse("materiel:engin", args=[e.pk]), "Fiche de l'engin"


REFERENTIELS = (
    Referentiel(
        cle="engins",
        groupe="Parc et matériel",
        libelle="Engins",
        singulier="engin",
        icone="engin",
        modele=Engin,
        champs=("type", "indicatif", "numero_parc", "immatriculation", "ordre", "kilometrage", "heures_moteur"),
        roles=PARC,
        portee="cis",
        colonnes=(
            ("Indicatif", lambda e: e.indicatif),
            ("Type", lambda e: e.type.code),
            ("Immatriculation", lambda e: e.immatriculation or "—"),
            ("Statut", lambda e: e.get_statut_display()),
        ),
        perimetre=lambda ctx: Engin.objects.filter(cis=ctx.cis).select_related("type"),
        archivage=Archivage(
            "statut",
            StatutEngin.EN_SERVICE,
            StatutEngin.REFORME,
            libelle="Réformer",
            libelle_restaurer="Remettre en service",
        ),
        preparer=_preparer_engin,
        rattacher=_fixer(cis="cis"),
        aide="Un engin réformé disparaît des plannings et des vérifications ; son historique est conservé.",
        lien=_lien_engin,
    ),
    Referentiel(
        cle="types-engins",
        groupe="Parc et matériel",
        libelle="Types d'engins",
        singulier="type d'engin",
        icone="engin",
        modele=TypeEngin,
        champs=("code", "libelle"),
        roles=PARC,
        portee="sdis",
        colonnes=(
            ("Code", lambda t: t.code),
            ("Libellé", lambda t: t.libelle),
            ("Engins", lambda t: t.nb_engins),
            ("Postes", lambda t: t.nb_postes),
        ),
        perimetre=lambda ctx: TypeEngin.objects.filter(sdis=ctx.sdis).annotate(
            nb_engins=Count("engins", distinct=True), nb_postes=Count("postes", distinct=True)
        ),
        archivage=Archivage("actif"),
        rattacher=_fixer(sdis="sdis"),
        aide="Un type regroupe les engins de même armement : ses postes d'armement et son arborescence "
        "de matériel valent pour tous ses engins. Archiver un type ne touche pas aux engins existants.",
        lien=_lien_type_engin,
        sous_liste=SousListe(
            cle="postes",
            titre="Armement en personnel : postes de ce type",
            champ="type_engin",
            elements=lambda t: t.postes.order_by("ordre", "libelle").prefetch_related("competences"),
        ),
    ),
    Referentiel(
        cle="postes",
        groupe="Parc et matériel",
        libelle="Postes d'armement",
        singulier="poste d'armement",
        icone="personnes",
        modele=PosteArmement,
        champs=("type_engin", "libelle", "fonction", "ordre", "obligatoire", "competences", "titres"),
        # RF-33 : géré avec le type d'engin, par les mêmes rôles (réserve A09 / T15 au second centre).
        roles=PARC,
        portee="sdis",
        colonnes=(
            ("Type", lambda p: p.type_engin.code),
            ("Poste", lambda p: p.libelle),
            ("Fonction", lambda p: p.get_fonction_display()),
            ("Compétences", lambda p: ", ".join(c.code for c in p.competences.all()) or "—"),
            ("Obligatoire", lambda p: _oui_non(p.obligatoire)),
        ),
        perimetre=lambda ctx: (
            PosteArmement.objects.filter(type_engin__sdis=ctx.sdis)
            .select_related("type_engin")
            .prefetch_related("competences")
        ),
        preparer=_preparer_poste,
        labels={"type_engin": "Type d'engin", "titres": "Titres requis", "competences": "Compétences requises"},
        widgets={"competences": forms.CheckboxSelectMultiple, "titres": forms.CheckboxSelectMultiple},
        aide="Supprimer un poste n'est possible que s'il n'a jamais été tenu sur une garde.",
    ),
    Referentiel(
        cle="articles",
        groupe="Parc et matériel",
        libelle="Articles",
        singulier="article",
        icone="boite",
        modele=Article,
        champs=("code", "libelle", "categorie", "unite", "perissable", "serialise"),
        roles=MATERIEL,
        portee="sdis",
        colonnes=(
            ("Code", lambda a: a.code),
            ("Libellé", lambda a: a.libelle),
            ("Catégorie", lambda a: a.get_categorie_display()),
            ("Périssable", lambda a: _oui_non(a.perissable)),
        ),
        perimetre=lambda ctx: Article.objects.filter(sdis=ctx.sdis),
        archivage=Archivage("actif"),
        rattacher=_fixer(sdis="sdis"),
    ),
    Referentiel(
        cle="emplacements",
        groupe="Parc et matériel",
        libelle="Emplacements",
        singulier="emplacement",
        icone="boite",
        modele=Emplacement,
        champs=("libelle", "engin", "ordre"),
        roles=MATERIEL,
        portee="cis",
        colonnes=(("Emplacement", lambda e: e.libelle), ("Engin", lambda e: e.engin or "Centre")),
        perimetre=lambda ctx: Emplacement.objects.filter(cis=ctx.cis).select_related("engin"),
        archivage=Archivage("actif"),
        preparer=_preparer_emplacement,
        rattacher=_fixer(cis="cis"),
    ),
    Referentiel(
        cle="dotations",
        groupe="Parc et matériel",
        libelle="Dotations des types d'engins",
        singulier="ligne de dotation",
        icone="liste",
        modele=DotationType,
        champs=("type_engin", "article", "quantite", "emplacement"),
        roles=MATERIEL,
        portee="sdis",
        colonnes=(
            ("Type", lambda d: d.type_engin.code),
            ("Article", lambda d: d.article.libelle),
            ("Quantité", lambda d: d.quantite),
            ("Emplacement", lambda d: d.emplacement),
        ),
        perimetre=lambda ctx: DotationType.objects.filter(type_engin__sdis=ctx.sdis).select_related(
            "type_engin", "article"
        ),
        preparer=_preparer_dotation,
        labels={"type_engin": "Type d'engin", "quantite": "Quantité attendue"},
        aide="La dotation donne les quantités attendues lors des vérifications.",
    ),
    Referentiel(
        cle="seuils",
        groupe="Parc et matériel",
        libelle="Seuils de stock",
        singulier="seuil",
        icone="alerte",
        modele=SeuilStock,
        champs=("article", "emplacement", "minimum"),
        roles=MATERIEL,
        portee="cis",
        colonnes=(
            ("Article", lambda s: s.article.libelle),
            ("Emplacement", lambda s: s.emplacement),
            ("Minimum", lambda s: s.minimum),
        ),
        perimetre=lambda ctx: SeuilStock.objects.filter(emplacement__cis=ctx.cis).select_related(
            "article", "emplacement__engin"
        ),
        preparer=_preparer_seuil,
    ),
    Referentiel(
        cle="gabarits",
        groupe="Vérifications",
        libelle="Parties de vérification",
        singulier="partie de vérification",
        icone="liste",
        modele=Gabarit,
        champs=("nom", "type_engin", "fonction", "description"),
        roles=VERIFS,
        portee="cis",
        colonnes=(
            ("Partie", lambda g: g.nom),
            ("Type", lambda g: g.type_engin.code if g.type_engin else "—"),
            ("Poste", lambda g: g.poste_libelle),
            ("Version", lambda g: (g.version_publiee() and f"v{g.version_publiee().numero}") or "Brouillon"),
        ),
        perimetre=lambda ctx: (
            Gabarit.objects.filter(Q(cis=ctx.cis) | Q(cis__isnull=True), sdis=ctx.sdis)
            .select_related("type_engin")
            .prefetch_related("versions")
        ),
        archivage=Archivage("actif"),
        preparer=_preparer_gabarit,
        rattacher=_rattacher_gabarit,
        labels={"nom": "Nom de la partie", "type_engin": "Type d'engin", "fonction": "Poste chargé"},
        aide="Le contenu (sections, points à vérifier) se modifie dans le concepteur.",
        lien=_lien_gabarit,
    ),
    Referentiel(
        cle="planifications",
        groupe="Vérifications",
        libelle="Planifications",
        singulier="planification",
        icone="calendrier",
        modele=Planification,
        champs=(
            "gabarit",
            "periodicite",
            "engin",
            "fonction",
            "jour_semaine",
            "jour_mois",
            "date_ponctuelle",
            "delai_heures",
        ),
        roles=VERIFS,
        portee="cis",
        colonnes=(
            ("Partie", lambda p: p.gabarit.nom),
            ("Périodicité", lambda p: p.get_periodicite_display()),
            ("Engin", lambda p: p.engin or "Tous du type"),
            ("Poste", lambda p: p.poste_libelle),
        ),
        perimetre=lambda ctx: Planification.objects.filter(cis=ctx.cis).select_related("gabarit", "engin"),
        archivage=Archivage("actif", libelle="Suspendre", libelle_restaurer="Réactiver"),
        preparer=_preparer_planification,
        rattacher=_fixer(cis="cis"),
        labels={
            "gabarit": "Partie de vérification",
            "periodicite": "Périodicité",
            "jour_mois": "Jour du mois (mensuelle)",
            "date_ponctuelle": "Date (ponctuelle)",
            "delai_heures": "À faire sous (heures)",
        },
    ),
    Referentiel(
        cle="creneaux-types",
        groupe="Planning du centre",
        libelle="Créneaux types",
        singulier="créneau type",
        icone="horloge",
        modele=ModeleCreneau,
        champs=("libelle", "code", "heure_debut", "duree_heures", "regime", "nuit", "jours", "ordre"),
        roles=CENTRE,
        portee="cis",
        colonnes=(
            ("Code", lambda m: m.code),
            ("Créneau", lambda m: m.libelle),
            ("Relève", lambda m: m.heure_debut.strftime("%H:%M")),
            ("Durée", lambda m: f"{m.duree_heures} h"),
            ("Régime", lambda m: m.get_regime_display()),
        ),
        perimetre=lambda ctx: ModeleCreneau.objects.filter(cis=ctx.cis),
        archivage=Archivage("actif"),
        preparer=_preparer_creneau_type,
        rattacher=_rattacher_creneau_type,
        labels={"heure_debut": "Heure de relève", "duree_heures": "Durée (heures)", "regime": "Régime"},
        aide="Les gardes du planning sont découpées selon ces créneaux. Archiver un créneau n'efface aucun planning.",
    ),
    Referentiel(
        cle="poj",
        groupe="Planning du centre",
        libelle="POJ : effectifs minimaux",
        singulier="objectif POJ",
        icone="poj",
        modele=ObjectifPOJ,
        champs=("type_engin", "modele", "effectif_min", "engins_a_armer", "jours", "mois"),
        roles=CENTRE,
        portee="cis",
        colonnes=(
            ("Type d'engin", lambda o: f"{o.type_engin.code} — {o.type_engin.libelle}"),
            ("Créneau", lambda o: o.modele.libelle if o.modele_id else "Tous les créneaux"),
            ("Effectif par engin", lambda o: o.effectif_min),
            ("Engins à armer", lambda o: o.engins_a_armer or "Tous"),
            ("Jours", lambda o: "".join(j if c == "1" else "·" for j, c in zip("LMMJVSD", o.jours, strict=False))),
            ("Saison", lambda o: o.saison),
        ),
        perimetre=lambda ctx: ObjectifPOJ.objects.filter(cis=ctx.cis).select_related("type_engin", "modele"),
        archivage=Archivage("actif", libelle="Suspendre", libelle_restaurer="Réactiver"),
        preparer=_preparer_poj,
        rattacher=_rattacher_poj,
        labels={
            "type_engin": "Type d'engin",
            "modele": "Créneau type",
            "effectif_min": "Effectif minimal par engin",
            "engins_a_armer": "Engins à armer",
            "mois": "Saison (mois concernés)",
        },
        aide="Le potentiel opérationnel journalier, par type d'engin : tous les engins d'un type sont armés de la "
        "même façon (tous les VSAV identiques). Un objectif propre à un créneau l'emporte sur l'objectif "
        "« tous les créneaux » du même type. Une saison (ex. saison sèche pour les CCF) se règle par les mois.",
    ),
    Referentiel(
        cle="classeurs-documents",
        groupe="Documents",
        libelle="Classeurs de documents",
        singulier="classeur",
        icone="boite",
        modele=Classeur,
        champs=("nom", "description", "ordre"),
        roles=CENTRE,
        portee="cis",
        colonnes=(
            ("Classeur", lambda c: c.nom),
            ("Description", lambda c: c.description or "—"),
            ("Documents", lambda c: c.nb_documents),
        ),
        perimetre=lambda ctx: Classeur.objects.filter(cis=ctx.cis).annotate(nb_documents=Count("documents")),
        archivage=Archivage("actif"),
        rattacher=_fixer(cis="cis"),
        aide="Les rubriques où se rangent les documents du centre. Archiver un classeur le retire des choix "
        "sans déclasser les documents qu'il contient.",
    ),
    Referentiel(
        cle="groupes-garde",
        groupe="Planning du centre",
        libelle="Groupes de garde et équipes",
        singulier="groupe de garde",
        icone="personnes",
        modele=Equipe,
        champs=("nom", "chef", "adjoint", "membres"),
        roles=CENTRE,
        portee="cis",
        colonnes=(
            ("Groupe", lambda e: e.nom),
            ("Chef", lambda e: e.chef or "—"),
            ("Adjoint", lambda e: e.adjoint or "—"),
            ("Membres", lambda e: e.membres.count()),
        ),
        perimetre=lambda ctx: Equipe.objects.filter(cis=ctx.cis).select_related("chef", "adjoint"),
        archivage=Archivage("actif"),
        preparer=_preparer_groupe,
        rattacher=_fixer(cis="cis"),
        labels={"nom": "Nom du groupe", "chef": "Chef de garde du groupe"},
        aide="Les groupes tournent selon les cycles du centre. Le chef désigné ici apparaît dans « Qui est qui ».",
    ),
    Referentiel(
        cle="chefs",
        groupe="Planning du centre",
        libelle="Chefs de garde et chefs d'agrès",
        singulier="désignation",
        icone="identite",
        modele=Habilitation,
        champs=("utilisateur", "role", "debut", "fin"),
        roles=CENTRE,
        portee="cis",
        colonnes=(
            ("Agent", lambda h: h.utilisateur.get_full_name() or h.utilisateur.username),
            ("Rôle", lambda h: h.get_role_display()),
            ("Depuis", lambda h: h.debut.strftime("%d/%m/%Y") if h.debut else "—"),
            ("Jusqu'au", lambda h: h.fin.strftime("%d/%m/%Y") if h.fin else "—"),
        ),
        perimetre=lambda ctx: Habilitation.objects.filter(cis=ctx.cis, role__in=ROLES_CHEFS).select_related(
            "utilisateur"
        ),
        archivage=Archivage("fin", None, timezone.localdate, libelle="Retirer", libelle_restaurer="Rétablir"),
        est_actif=lambda h: h.fin is None or h.fin > timezone.localdate(),
        preparer=_preparer_chef,
        rattacher=_rattacher_chef,
        labels={"role": "Désigné comme", "debut": "Du", "fin": "Au (vide : sans limite)"},
        aide="Désigner un chef de garde ou un chef d'agrès lui donne les droits correspondants sur ce centre. "
        "Retirer clôt la désignation à la date du jour : l'historique est conservé.",
    ),
    Referentiel(
        cle="competences",
        groupe="Personnel et formation",
        libelle="Compétences",
        singulier="compétence",
        icone="diplome",
        modele=Competence,
        champs=(
            "code",
            "libelle",
            "categorie",
            "domaine",
            "duree_validite_mois",
            "fmpa_heures",
            "fmpa_periode_mois",
            "prerequis",
            "titres_requis",
        ),
        roles=FORMATION,
        portee="sdis",
        colonnes=(
            ("Code", lambda c: c.code),
            ("Libellé", lambda c: c.libelle),
            ("Catégorie", lambda c: c.get_categorie_display()),
            ("Domaine", lambda c: c.domaine or "—"),
        ),
        perimetre=lambda ctx: Competence.objects.filter(sdis=ctx.sdis),
        archivage=Archivage("active"),
        preparer=lambda f, ctx: _dans_sdis(
            f,
            ctx,
            prerequis=Competence.objects.filter(sdis=ctx.sdis, active=True).exclude(pk=f.instance.pk),
            titres_requis=TypeTitre.objects.filter(sdis=ctx.sdis),
        ),
        rattacher=_fixer(sdis="sdis"),
        widgets={"prerequis": forms.CheckboxSelectMultiple, "titres_requis": forms.CheckboxSelectMultiple},
        labels={"prerequis": "Prérequis (compétences couvertes)"},
        aide="Une compétence détenue vaut aussi ses prérequis, de proche en proche : un chef d'équipe incendie "
        "est proposé sur les postes d'équipier incendie sans qu'il faille lui saisir l'équipier. Pour qu'une "
        "compétence couvre un poste d'un autre domaine (ex. équipier SAP), ajoutez-la à ses prérequis.",
    ),
    Referentiel(
        cle="articles-tenue",
        groupe="Habillement",
        libelle="Articles de tenue",
        singulier="article de tenue",
        icone="boite",
        modele=ArticleTenue,
        champs=("code", "libelle", "type_taille"),
        roles=HABILLEMENT,
        portee="sdis",
        colonnes=(
            ("Code", lambda a: a.code),
            ("Libellé", lambda a: a.libelle),
            ("Taille selon", lambda a: a.get_type_taille_display()),
        ),
        perimetre=lambda ctx: ArticleTenue.objects.filter(sdis=ctx.sdis),
        archivage=Archivage("actif"),
        rattacher=_fixer(sdis="sdis"),
        aide="Pièces de tenue suivies : la taille de l'agent est reprise selon le type choisi.",
    ),
    Referentiel(
        cle="dotations-tenue",
        groupe="Habillement",
        libelle="Dotations types",
        singulier="dotation type",
        icone="liste",
        modele=DotationTenue,
        champs=("article", "quantite", "statut", "grade"),
        roles=HABILLEMENT,
        portee="sdis",
        colonnes=(
            ("Article", lambda d: d.article.libelle),
            ("Quantité", lambda d: d.quantite),
            ("Statut", lambda d: d.get_statut_display() or "Tous"),
            ("Grade", lambda d: d.grade or "Tous"),
        ),
        perimetre=lambda ctx: DotationTenue.objects.filter(sdis=ctx.sdis).select_related("article", "grade"),
        archivage=Archivage("actif"),
        preparer=lambda f, ctx: _dans_sdis(
            f,
            ctx,
            article=ArticleTenue.objects.filter(sdis=ctx.sdis, actif=True),
            grade=Grade.objects.filter(sdis=ctx.sdis),
        ),
        rattacher=_fixer(sdis="sdis"),
        aide="Ce que chaque agent doit détenir. Pour un même article, la règle la plus précise "
        "l'emporte : grade, puis statut, puis tous les agents.",
    ),
    Referentiel(
        cle="grades",
        groupe="Personnel et formation",
        libelle="Grades",
        singulier="grade",
        icone="identite",
        modele=Grade,
        champs=("code", "libelle", "ordre"),
        roles=ADMIN,
        portee="sdis",
        colonnes=(("Code", lambda g: g.code), ("Grade", lambda g: g.libelle), ("Ordre", lambda g: g.ordre)),
        perimetre=lambda ctx: Grade.objects.filter(sdis=ctx.sdis),
        rattacher=_fixer(sdis="sdis"),
        aide="L'ordre sert aux tris (du plus élevé au plus bas). Un grade porté par un agent ne se supprime pas.",
    ),
    Referentiel(
        cle="types-titres",
        groupe="Personnel et formation",
        libelle="Permis et titres",
        singulier="type de titre",
        icone="diplome",
        modele=TypeTitre,
        champs=("code", "libelle", "categorie"),
        roles=RH,
        portee="sdis",
        colonnes=(
            ("Code", lambda t: t.code),
            ("Titre", lambda t: t.libelle),
            ("Catégorie", lambda t: t.get_categorie_display()),
        ),
        perimetre=lambda ctx: TypeTitre.objects.filter(sdis=ctx.sdis),
        rattacher=_fixer(sdis="sdis"),
        labels={"categorie": "Catégorie"},
        aide="Permis et titres exigés par certains postes d'armement (ex. permis C pour conduire un FPT).",
    ),
    Referentiel(
        cle="motifs-absence",
        groupe="Personnel et formation",
        libelle="Motifs d'absence",
        singulier="motif d'absence",
        icone="calendrier",
        modele=MotifAbsence,
        champs=("code", "libelle"),
        roles=RH,
        portee="sdis",
        colonnes=(("Code", lambda m: m.code), ("Motif", lambda m: m.libelle)),
        perimetre=lambda ctx: MotifAbsence.objects.filter(sdis=ctx.sdis),
        rattacher=_fixer(sdis="sdis"),
    ),
    Referentiel(
        cle="modeles-messages",
        groupe="Comptes et organisation",
        libelle="Modèles de messages",
        singulier="modèle de message",
        icone="message",
        modele=ModeleMessage,
        champs=("code", "libelle", "titre", "corps", "sms"),
        roles=ADMIN,
        portee="sdis",
        colonnes=(("Code", lambda m: m.code), ("Message", lambda m: m.libelle)),
        perimetre=lambda ctx: ModeleMessage.objects.filter(sdis=ctx.sdis),
        rattacher=_fixer(sdis="sdis"),
        labels={"corps": "Texte du message", "sms": "Version SMS"},
        aide="Textes envoyés par l'application (confirmation de garde, rappel de visite…). "
        "Les champs entre accolades sont remplacés à l'envoi : gardez-les.",
    ),
    Referentiel(
        cle="utilisateurs",
        groupe="Comptes et organisation",
        libelle="Utilisateurs",
        singulier="utilisateur",
        icone="utilisateur",
        modele=get_user_model(),
        champs=("username", "first_name", "last_name", "email"),
        roles=ADMIN,
        portee="sdis",
        colonnes=(
            ("Identifiant", lambda u: u.username),
            ("Nom", lambda u: u.get_full_name() or "—"),
            ("Rôles", lambda u: ", ".join(sorted({h.get_role_display() for h in u.habilitations.all()})) or "—"),
        ),
        perimetre=lambda ctx: get_user_model().objects.order_by("username").prefetch_related("habilitations"),
        archivage=Archivage("is_active", libelle="Désactiver", libelle_restaurer="Réactiver"),
        preparer=_preparer_utilisateur,
        rattacher=_rattacher_utilisateur,
        aide="Désactiver un compte le déconnecte partout ; ses actions passées restent au journal.",
    ),
    Referentiel(
        cle="habilitations",
        groupe="Comptes et organisation",
        libelle="Habilitations",
        singulier="habilitation",
        icone="cadenas",
        modele=Habilitation,
        champs=("utilisateur", "role", "groupement", "cis", "debut", "fin"),
        roles=ADMIN,
        portee="sdis",
        colonnes=(
            ("Utilisateur", lambda h: h.utilisateur.get_full_name() or h.utilisateur.username),
            ("Rôle", lambda h: h.get_role_display()),
            ("Périmètre", _perimetre_habilitation),
            ("Jusqu'au", lambda h: h.fin.strftime("%d/%m/%Y") if h.fin else "—"),
        ),
        perimetre=lambda ctx: Habilitation.objects.select_related("utilisateur", "cis", "groupement", "sdis"),
        archivage=Archivage("fin", None, timezone.localdate, libelle="Retirer", libelle_restaurer="Rétablir"),
        est_actif=lambda h: h.fin is None or h.fin > timezone.localdate(),
        preparer=_preparer_habilitation,
        rattacher=_rattacher_habilitation,
        labels={"role": "Rôle", "debut": "Du", "fin": "Au (vide : sans limite)"},
        aide="Retirer un rôle le clôt à la date du jour : l'historique des droits est conservé.",
    ),
    Referentiel(
        cle="cis",
        groupe="Comptes et organisation",
        libelle="Centres (CIS)",
        singulier="centre",
        icone="flamme",
        modele=CIS,
        champs=("groupement", "code", "nom"),
        roles=ADMIN,
        portee="sdis",
        colonnes=(("Code", lambda c: c.code), ("Nom", lambda c: c.nom), ("Groupement", lambda c: c.groupement.nom)),
        perimetre=lambda ctx: CIS.objects.filter(groupement__sdis=ctx.sdis).select_related("groupement"),
        archivage=Archivage("actif", libelle="Fermer", libelle_restaurer="Rouvrir"),
        preparer=_preparer_cis,
    ),
    Referentiel(
        cle="groupements",
        groupe="Comptes et organisation",
        libelle="Groupements",
        singulier="groupement",
        icone="personnes",
        modele=Groupement,
        champs=("nom",),
        roles=ADMIN,
        portee="sdis",
        colonnes=(("Nom", lambda g: g.nom), ("Centres", lambda g: g.centres.count())),
        perimetre=lambda ctx: Groupement.objects.filter(sdis=ctx.sdis),
        archivage=Archivage("actif"),
        rattacher=_fixer(sdis="sdis"),
    ),
)

PAR_CLE = {r.cle: r for r in REFERENTIELS}
ROLES_PARAMETRAGE = tuple({role for r in REFERENTIELS for role in r.roles})


def formulaire_pour(ref: Referentiel):
    meta = type(
        "Meta", (), {"model": ref.modele, "fields": list(ref.champs), "labels": ref.labels, "widgets": ref.widgets}
    )
    return type(f"Formulaire{ref.modele.__name__}", (FormulaireKazern,), {"Meta": meta})
