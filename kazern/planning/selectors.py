"""Lectures du planning : postes à pourvoir, candidats, compteurs (spec 4.3, 4.7)."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from kazern.competences.eligibilite import Exigence
from kazern.core.feries import est_ferie
from kazern.core.temps import duree_heures, fuseau
from kazern.personnel.models import Agent

from .models import AffectationGarde, Creneau, Cycle, Disponibilite, ObjectifPOJ, Regime


@dataclass(frozen=True)
class PosteAPourvoir:
    creneau_id: int
    engin_id: int
    engin: str
    poste_id: int
    poste: str
    fonction: str
    ordre: tuple
    exigence: Exigence


def exigence_du_poste(poste) -> Exigence:
    return Exigence(
        libelle=f"{poste.type_engin.code} — {poste.libelle}",
        competences=tuple(sorted(c.id for c in poste.competences.all())),
        titres=tuple(sorted(t.id for t in poste.titres.all())),
        fonction=poste.get_fonction_display().lower(),
        noms_titres=tuple((t.id, t.libelle) for t in poste.titres.all()),
    )


def postes_du_creneau(creneau: Creneau) -> list[PosteAPourvoir]:
    postes = []
    engins = (
        creneau.engins.select_related("type")
        .prefetch_related("type__postes__competences", "type__postes__titres")
        .order_by("ordre", "indicatif")
    )
    for engin in engins:
        for poste in engin.type.postes.all():
            postes.append(
                PosteAPourvoir(
                    creneau_id=creneau.id,
                    engin_id=engin.id,
                    engin=engin.indicatif,
                    poste_id=poste.id,
                    poste=poste.libelle,
                    fonction=poste.fonction,
                    ordre=(engin.ordre, engin.id, poste.ordre, poste.id),
                    exigence=exigence_du_poste(poste),
                )
            )
    return postes


def agents_du_cis_sur_periode(cis_id: int, debut: date, fin: date):
    """Agents affectés (principal ou secondaire) au CIS à un moment de la période."""
    return (
        Agent.objects.filter(actif=True, affectations__cis_id=cis_id, affectations__debut__lte=fin)
        .filter(Q(affectations__fin__isnull=True) | Q(affectations__fin__gte=debut))
        .distinct()
        .select_related("grade")
    )


@dataclass
class Presences:
    """Qui est disponible pour quel créneau : équipe de garde du cycle ou disponibilité déclarée."""

    par_creneau: dict[int, set[int]] = field(default_factory=lambda: defaultdict(set))


def natures_acceptees(regime: str) -> set[str]:
    """Une disponibilité d'astreinte ne vaut que pour l'astreinte, une de garde postée pour la garde postée."""
    if regime == "astreinte":
        return {"astreinte"}
    if regime == "garde_postee":
        return {"garde"}
    return {"garde", "astreinte"}


def couvre(intervalles, debut, fin) -> bool:
    """Vrai si l'union des plages couvre [début, fin) sans trou (plages bout à bout acceptées)."""
    curseur = debut
    for d, f in sorted(intervalles):
        if d > curseur:
            return False
        curseur = max(curseur, f)
        if curseur >= fin:
            return True
    return curseur >= fin


def presences(creneaux: list[Creneau]) -> Presences:
    resultat = Presences()
    if not creneaux:
        return resultat
    cis_id = creneaux[0].planning.cis_id
    tz = fuseau()
    cycles = list(Cycle.objects.filter(cis_id=cis_id, actif=True).prefetch_related())
    from .models import Equipe

    membres = {e.id: set(e.membres.values_list("id", flat=True)) for e in Equipe.objects.filter(cis_id=cis_id)}
    debut = min(c.debut for c in creneaux)
    fin = max(c.fin for c in creneaux)
    plages = defaultdict(list)  # (agent, nature) → [(début, fin)]
    for agent_id, d_debut, d_fin, nature in Disponibilite.objects.filter(
        cis_id=cis_id, debut__lt=fin, fin__gt=debut
    ).values_list("agent_id", "debut", "fin", "nature"):
        plages[(agent_id, nature)].append((d_debut, d_fin))
    for creneau in creneaux:
        jour = creneau.debut.astimezone(tz).date()
        for cycle in cycles:
            if cycle.modele_id == creneau.modele_id:
                equipe_id = cycle.equipe_du_jour(jour)
                if equipe_id:
                    resultat.par_creneau[creneau.id] |= membres.get(equipe_id, set())
        natures = natures_acceptees(creneau.regime)
        for (agent_id, nature), intervalles in plages.items():
            if nature in natures and couvre(intervalles, creneau.debut, creneau.fin):
                resultat.par_creneau[creneau.id].add(agent_id)
    return resultat


# --- Compteurs (spec 4.7) ---------------------------------------------------------------------


@dataclass
class Compteur:
    heures_garde: float = 0
    heures_astreinte: float = 0
    gardes: int = 0
    nuits: int = 0
    week_ends: int = 0
    feries: int = 0

    @property
    def heures_total(self):
        return self.heures_garde + self.heures_astreinte


def caracteriser(debut: datetime, fin: datetime, nuit: bool, feries_locaux=()) -> tuple[bool, bool, bool]:
    tz = fuseau()
    local = debut.astimezone(tz)
    jours = {local.date(), (fin - timedelta(seconds=1)).astimezone(tz).date()}
    week_end = any(j.weekday() >= 5 for j in jours)
    ferie = any(est_ferie(j, feries_locaux) for j in jours)
    return nuit, week_end, ferie


def compteurs(agent_ids, debut: datetime, fin: datetime, feries_locaux=()) -> dict[int, Compteur]:
    resultat = {agent_id: Compteur() for agent_id in agent_ids}
    affectations = AffectationGarde.objects.filter(agent_id__in=agent_ids, debut__lt=fin, fin__gt=debut).select_related(
        "creneau__modele"
    )
    for a in affectations:
        c = resultat[a.agent_id]
        heures = duree_heures(a.debut, a.fin)
        if a.regime == Regime.ASTREINTE:
            c.heures_astreinte += heures
        else:
            c.heures_garde += heures
        c.gardes += 1
        nuit, week_end, ferie = caracteriser(
            a.debut, a.fin, a.creneau.modele.nuit or a.creneau.modele.duree_heures >= 24, feries_locaux
        )
        c.nuits += nuit
        c.week_ends += week_end
        c.feries += ferie
    return resultat


def affectations_du_creneau(creneau: Creneau):
    return creneau.affectations.select_related("agent__grade", "engin", "poste")


# --- Vues : calendrier mensuel, feuille de garde, planning individuel (spec 4.6) -----------------


@dataclass
class CaseCreneau:
    creneau: Creneau
    pourvus: int
    total: int
    manquants: int  # postes obligatoires non tenus

    @property
    def etat(self) -> str:
        if self.total == 0:
            return "inactif"
        if self.manquants:
            return "alerte"
        if self.pourvus < self.total:
            return "attente"
        return "ok"


@dataclass
class JourCalendrier:
    jour: date
    dans_le_mois: bool
    aujourd_hui: bool
    ferie: bool
    week_end: bool
    cases: list[CaseCreneau] = field(default_factory=list)
    equipe: str = ""


def grille_mensuelle(planning, feries_locaux=(), aujourd_hui: date | None = None) -> list[list[JourCalendrier]]:
    """Semaines (lundi → dimanche) couvrant le mois, avec taux de remplissage de chaque créneau."""
    from django.db.models import Count

    from .models import Equipe

    tz = fuseau()
    creneaux = (
        planning.creneaux.select_related("modele")
        .prefetch_related("engins__type__postes")
        .annotate(nb_pourvus=Count("affectations", filter=Q(affectations__poste__isnull=False)))
    )
    par_jour: dict[date, list[CaseCreneau]] = defaultdict(list)
    tenus = defaultdict(set)
    for creneau_id, engin_id, poste_id in AffectationGarde.objects.filter(creneau__planning=planning).values_list(
        "creneau_id", "engin_id", "poste_id"
    ):
        tenus[creneau_id].add((engin_id, poste_id))
    for c in creneaux:
        postes = [(e.id, p) for e in c.engins.all() for p in e.type.postes.all()]
        manquants = sum(1 for e_id, p in postes if p.obligatoire and (e_id, p.id) not in tenus[c.id])
        par_jour[c.debut.astimezone(tz).date()].append(CaseCreneau(c, c.nb_pourvus, len(postes), manquants))
    cycles = list(Cycle.objects.filter(cis_id=planning.cis_id, actif=True))
    noms = dict(Equipe.objects.filter(cis_id=planning.cis_id).values_list("id", "nom"))
    aujourd_hui = aujourd_hui or timezone.now().astimezone(tz).date()
    debut = planning.mois - timedelta(days=planning.mois.weekday())
    semaines, jour = [], debut
    while jour.month == planning.mois.month or jour < planning.mois:
        semaine = []
        for _ in range(7):
            equipes = [noms.get(c.equipe_du_jour(jour), "") for c in cycles]
            semaine.append(
                JourCalendrier(
                    jour=jour,
                    dans_le_mois=jour.month == planning.mois.month,
                    aujourd_hui=jour == aujourd_hui,
                    ferie=est_ferie(jour, feries_locaux),
                    week_end=jour.weekday() >= 5,
                    cases=sorted(par_jour.get(jour, []), key=lambda c: (c.creneau.modele.ordre, c.creneau.debut)),
                    equipe=" / ".join(e for e in equipes if e),
                )
            )
            jour += timedelta(days=1)
        semaines.append(semaine)
    return semaines


@dataclass
class LignePoste:
    engin_id: int
    poste_id: int
    poste: str
    fonction: str
    obligatoire: bool
    affectation: AffectationGarde | None


@dataclass
class EnginArme:
    engin: object
    lignes: list[LignePoste]

    @property
    def armable(self) -> bool:
        return all(ligne.affectation for ligne in self.lignes if ligne.obligatoire)

    @property
    def indisponibles(self) -> int:
        """Agents présents mais indisponibles (RF-35) : l'engin reste armé, son départ en dépend."""
        return sum(
            1 for ligne in self.lignes if ligne.affectation and getattr(ligne.affectation, "indisponibilite", None)
        )


def armement(creneau: Creneau) -> tuple[list[EnginArme], list[AffectationGarde]]:
    """Feuille de garde d'un créneau : par engin, chaque poste et son titulaire ; puis les renforts."""
    from .garde_du_jour import indisponibilites_en_cours

    affectations = list(affectations_du_creneau(creneau))
    # RF-35 : présent mais indisponible (déclaré par le chef de garde), visible partout où la garde s'affiche.
    indisponibles = indisponibilites_en_cours(affectations)
    for a in affectations:
        a.indisponibilite = indisponibles.get(a.pk)
    par_poste = {(a.engin_id, a.poste_id): a for a in affectations if a.poste_id}
    engins = []
    for engin in creneau.engins.select_related("type").prefetch_related("type__postes").order_by("ordre", "indicatif"):
        lignes = [
            LignePoste(
                engin.id, p.id, p.libelle, p.get_fonction_display(), p.obligatoire, par_poste.get((engin.id, p.id))
            )
            for p in engin.type.postes.all()
        ]
        engins.append(EnginArme(engin, lignes))
    renforts = [a for a in affectations if not a.poste_id]
    return engins, renforts


def creneaux_du_jour(cis_id: int, jour: date):
    tz = fuseau()
    debut = datetime.combine(jour, datetime.min.time(), tzinfo=tz)
    return (
        Creneau.objects.filter(planning__cis_id=cis_id, debut__gte=debut, debut__lt=debut + timedelta(days=1))
        .select_related("modele", "planning__cis")
        .order_by("debut", "modele__ordre")
    )


def gardes_de_l_agent(agent, debut: datetime, fin: datetime, publies_seulement=True):
    from .models import Planning

    qs = AffectationGarde.objects.filter(agent=agent, debut__lt=fin, fin__gt=debut).select_related(
        "creneau__modele", "creneau__planning__cis", "engin", "poste"
    )
    if publies_seulement:
        qs = qs.exclude(creneau__planning__etat=Planning.Etat.BROUILLON)
    return qs.order_by("debut")


# --- POJ : effectifs minimaux par type d'engin (P5.2, décision H3) --------------------------------


@dataclass
class LignePOJ:
    """Couverture d'un objectif POJ (un type d'engin) sur un créneau."""

    creneau: Creneau
    type_engin: object
    attendu: int  # effectif minimal × engins à armer
    affectes: int  # agents affectés sur les engins retenus, plafonnés à l'effectif minimal de chacun
    manque: int
    engins: list = field(default_factory=list)  # [(engin, affectés)] des engins retenus pour l'armement
    engins_manquants: int = 0  # engins à armer que le centre n'a pas

    @property
    def tenu(self) -> bool:
        return self.manque == 0

    @property
    def libelle_manque(self) -> str:
        return f"{self.manque} manquant{'s' if self.manque > 1 else ''}"


def couverture_poj(cis_id: int, creneaux, objectifs_actifs=None, exclure_affectations=()) -> list[LignePOJ]:
    """Pour chaque créneau et chaque type d'engin qui a un objectif : attendu, affecté, manquant (3 requêtes).

    L'objectif propre au créneau type l'emporte sur l'objectif « tous créneaux » du même type. Sur un
    créneau, les engins retenus sont les mieux armés du type (hors réformés), à hauteur des engins à armer
    (tous si le champ est vide). Le manque est la somme, engin par engin, des agents qui manquent pour
    atteindre l'effectif minimal : un engin trop armé ne compense pas un engin vide. Un engin à armer que le
    centre n'a pas compte pour tout son effectif. `objectifs_actifs` évite de relire les objectifs.
    Plusieurs objectifs d'un même type et créneau type peuvent coexister s'ils ne se chevauchent pas (jours ×
    saison) : celui qui concerne le jour s'applique. `exclure_affectations` retire des affectations du décompte
    (prévisions : agent absent ou plus éligible à la date du créneau).
    """
    from kazern.materiel.models import Engin, StatutEngin

    creneaux = list(creneaux)
    if not creneaux:
        return []
    if objectifs_actifs is None:  # sinon, déjà lus par l'appelant (avec select_related("type_engin"))
        objectifs_actifs = ObjectifPOJ.objects.filter(cis_id=cis_id, actif=True).select_related("type_engin")
    objectifs = defaultdict(list)
    for o in objectifs_actifs:
        objectifs[(o.type_engin_id, o.modele_id)].append(o)
    if not objectifs:
        return []
    types = {o.type_engin_id: o.type_engin for liste in objectifs.values() for o in liste}
    par_type = defaultdict(list)
    for engin in (
        Engin.objects.filter(cis_id=cis_id, type_id__in=types)
        .exclude(statut=StatutEngin.REFORME)
        .order_by("ordre", "indicatif")
    ):
        par_type[engin.type_id].append(engin)
    comptes = defaultdict(int)
    affectations = AffectationGarde.objects.filter(creneau__in=creneaux, engin__isnull=False)
    if exclure_affectations:
        affectations = affectations.exclude(pk__in=list(exclure_affectations))
    for creneau_id, engin_id in affectations.values_list("creneau_id", "engin_id"):
        comptes[(creneau_id, engin_id)] += 1
    lignes = []
    for creneau in creneaux:
        jour = creneau.debut.astimezone(fuseau()).date()
        for type_id, type_engin in sorted(types.items(), key=lambda t: t[1].code):
            o = next((x for x in objectifs.get((type_id, creneau.modele_id), ()) if x.concerne(jour)), None) or next(
                (x for x in objectifs.get((type_id, None), ()) if x.concerne(jour)), None
            )
            if o is None:
                continue
            engins = par_type.get(type_id, [])
            a_armer = o.engins_a_armer or len(engins)
            retenus = sorted(engins, key=lambda e: -comptes[(creneau.pk, e.pk)])[:a_armer]
            manquants = max(a_armer - len(retenus), 0)
            details = [(e, comptes[(creneau.pk, e.pk)]) for e in retenus]
            lignes.append(
                LignePOJ(
                    creneau=creneau,
                    type_engin=type_engin,
                    attendu=o.effectif_min * a_armer,
                    affectes=sum(min(n, o.effectif_min) for _, n in details),
                    manque=sum(max(o.effectif_min - n, 0) for _, n in details) + o.effectif_min * manquants,
                    engins=details,
                    engins_manquants=manquants,
                )
            )
    return lignes


# --- Disponibilités déclarées, vue du centre (demande du porteur du 12/12/2026) -----------------


@dataclass
class JourDisponibles:
    jour: date
    lignes: list  # [(modèle, [agents déclarés disponibles sur tout le créneau])]


def disponibles_du_mois(cis, mois: date, nature: str = "garde") -> tuple[list[JourDisponibles], list]:
    """Pour chaque jour et chaque créneau type du mois, les agents qui se sont déclarés disponibles.

    Un agent compte s'il a coché le créneau type ou si ses plages couvrent tout le créneau (même règle
    que les candidats). Renvoie aussi les agents du centre, pour le filtre par agent. 3 requêtes.
    """
    from dateutil.relativedelta import relativedelta

    from kazern.core.temps import periode_creneau

    from .models import ModeleCreneau

    fin_mois = mois + relativedelta(months=1)
    agents = list(agents_du_cis_sur_periode(cis.pk, mois, fin_mois).order_by("nom", "prenom"))
    par_id = {a.id: a for a in agents}
    modeles = list(ModeleCreneau.objects.filter(cis=cis, actif=True))
    tz = fuseau()
    debut_periode = datetime.combine(mois, datetime.min.time(), tzinfo=tz)
    plages = defaultdict(list)
    for agent_id, d, f in Disponibilite.objects.filter(
        cis=cis, nature=nature, debut__lt=debut_periode + relativedelta(months=1, days=2), fin__gt=debut_periode
    ).values_list("agent_id", "debut", "fin"):
        plages[agent_id].append((d, f))
    jours = []
    jour = mois
    while jour < fin_mois:
        lignes = []
        for modele in modeles:
            if modele.jours[jour.weekday()] != "1":
                continue
            debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
            presents = [
                par_id[a] for a, intervalles in plages.items() if a in par_id and couvre(intervalles, debut, fin)
            ]
            lignes.append((modele, sorted(presents, key=lambda a: (a.nom, a.prenom))))
        jours.append(JourDisponibles(jour, lignes))
        jour += timedelta(days=1)
    return jours, agents
