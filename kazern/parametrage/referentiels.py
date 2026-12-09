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
from django.db.models import Q
from django.utils import timezone

from kazern.competences.models import Competence
from kazern.comptes.models import Habilitation, Role
from kazern.core.formulaires import FormulaireKazern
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
from kazern.organisation.models import CIS, Groupement
from kazern.personnel.models import Grade, TypeTitre
from kazern.rh.models import ArticleTenue, DotationTenue
from kazern.verifications.forms import CHOIX_POSTES, JOURS
from kazern.verifications.models import Gabarit, Planification

R = Role
ADMIN = (R.ADMINISTRATEUR,)
MATERIEL = (R.REFERENT_MATERIEL, R.ADMINISTRATEUR)
PARC = (R.REFERENT_MATERIEL, R.CHEF_CENTRE, R.ADMINISTRATEUR)
VERIFS = (R.REFERENT_MATERIEL, R.CHEF_CENTRE, R.ADMINISTRATEUR)
FORMATION = (R.ADMINISTRATEUR, R.REFERENT_FORMATION)
HABILLEMENT = (R.GESTIONNAIRE_RH, R.CHEF_CENTRE, R.ADMINISTRATEUR)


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
        roles=ADMIN,
        portee="sdis",
        colonnes=(("Code", lambda t: t.code), ("Libellé", lambda t: t.libelle), ("Engins", lambda t: t.engins.count())),
        perimetre=lambda ctx: TypeEngin.objects.filter(sdis=ctx.sdis),
        archivage=Archivage("actif"),
        rattacher=_fixer(sdis="sdis"),
    ),
    Referentiel(
        cle="postes",
        groupe="Parc et matériel",
        libelle="Postes d'armement",
        singulier="poste d'armement",
        icone="personnes",
        modele=PosteArmement,
        champs=("type_engin", "libelle", "fonction", "ordre", "obligatoire", "competences", "titres"),
        roles=ADMIN,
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
