"""Règles des fiches de vérification (spec 10, 21.5).

- Concepteur : un brouillon se modifie librement ; publier le fige.
- Planification : les fiches du jour sont créées une seule fois et assignées au poste
  défini (chef d'agrès par défaut) de la garde en cours.
- Synchronisation hors ligne : chaque saisie porte un UUID client. Rejouer une saisie ne
  crée rien ; une saisie pour une fiche déjà signée devient un conflit à arbitrer ; une saisie
  signée pendant la garde mais reçue après attend la validation du chef de garde (T41).
- Suites : chaque non-conformité ouvre une anomalie ; un élément critique non conforme
  propose l'indisponibilité de l'engin et alerte le chef de garde.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import connection, transaction
from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.temps import instant_local
from kazern.materiel import services as materiel
from kazern.materiel.models import Anomalie, Engin, Fonction, StatutEngin
from kazern.notifications.services import notifier
from kazern.organisation.valeurs_par_defaut import defaut
from kazern.planning.models import AffectationGarde, Creneau, Planning

from .models import Conflit, Fiche, Gabarit, Periodicite, PhotoFiche, Planification, TypeElement, VersionGabarit

HEURE_DEFAUT = time.fromisoformat(defaut("planning.heure_releve"))
DELAI_RECEPTION = timedelta(hours=defaut("verifications.delai_reception_heures"))
TAILLE_MAX_PHOTO = 2 * 1024 * 1024
TAILLE_MAX_SIGNATURE = 200 * 1024


def nouvel_identifiant() -> str:
    return secrets.token_hex(3)


# --- Concepteur (spec 10.1) --------------------------------------------------------------


def creer_gabarit(sdis, nom: str, *, type_engin=None, cis=None, description="", structure=None, fonction="") -> Gabarit:
    gabarit = Gabarit.objects.create(
        sdis=sdis, nom=nom, type_engin=type_engin, cis=cis, description=description, fonction=fonction
    )
    VersionGabarit.objects.create(gabarit=gabarit, numero=1, structure=structure or {"sections": []})
    return gabarit


def brouillon_modifiable(gabarit: Gabarit) -> VersionGabarit:
    """Le brouillon en cours, ou un nouveau brouillon copié de la dernière version publiée."""
    brouillon = gabarit.brouillon()
    if brouillon:
        return brouillon
    derniere = gabarit.versions.order_by("-numero").first()
    return VersionGabarit.objects.create(
        gabarit=gabarit,
        numero=(derniere.numero if derniere else 0) + 1,
        structure=copy.deepcopy(derniere.structure) if derniere else {"sections": []},
    )


def valider_structure(structure: dict) -> None:
    sections = structure.get("sections", [])
    if not sections or not any(s.get("elements") for s in sections):
        raise ValidationError("Ajoutez au moins une section avec un élément avant de publier.")
    vus = set()
    for section in sections:
        if not section.get("titre", "").strip():
            raise ValidationError("Chaque section a un titre.")
        for e in section.get("elements", []):
            if e.get("id") in vus:
                raise ValidationError("Identifiant d'élément en double.")
            vus.add(e.get("id"))
            if e.get("type") not in TypeElement.values or not e.get("libelle", "").strip():
                raise ValidationError(f"Élément incomplet dans « {section['titre']} ».")
            if e["type"] == TypeElement.VALEUR and e.get("min") is None and e.get("max") is None:
                raise ValidationError(f"« {e['libelle']} » : indiquez au moins un seuil.")


@transaction.atomic
def publier(version: VersionGabarit, par) -> VersionGabarit:
    if not version.brouillon:
        raise ValidationError("Cette version est déjà publiée.")
    valider_structure(version.structure)
    version.publiee_le = timezone.now()
    version.publiee_par = par
    version.save(update_fields=["publiee_le", "publiee_par"])
    journaliser(EvenementAudit.Action.MODIFICATION, acteur=par, objet=version, apres={"publiee": version.numero})
    return version


def _sections(version: VersionGabarit) -> list[dict]:
    return version.structure.setdefault("sections", [])


def ajouter_section(version: VersionGabarit, titre: str) -> dict:
    section = {"id": nouvel_identifiant(), "titre": titre.strip()[:80] or "Nouvelle section", "elements": []}
    _sections(version).append(section)
    version.save()
    return section


def trouver(version: VersionGabarit, section_id: str, element_id: str | None = None):
    for section in _sections(version):
        if section["id"] == section_id:
            if element_id is None:
                return section, None
            for element in section["elements"]:
                if element["id"] == element_id:
                    return section, element
    raise ValidationError("Élément introuvable.")


def enregistrer_element(version: VersionGabarit, section_id: str, donnees: dict, element_id: str | None = None):
    section, element = trouver(version, section_id, element_id)
    if element is None:
        element = {"id": nouvel_identifiant()}
        section["elements"].append(element)
    for cle in ("libelle", "type", "critique", "aide", "attendu", "article", "min", "max", "unite"):
        element.pop(cle, None)
    element.update({k: v for k, v in donnees.items() if v not in (None, "")})
    element["critique"] = bool(donnees.get("critique"))
    version.save()
    return element


def supprimer(version: VersionGabarit, section_id: str, element_id: str | None = None) -> None:
    section, element = trouver(version, section_id, element_id)
    if element is None:
        _sections(version).remove(section)
    else:
        section["elements"].remove(element)
    version.save()


def deplacer(version: VersionGabarit, section_id: str, sens: int, element_id: str | None = None) -> None:
    section, element = trouver(version, section_id, element_id)
    liste = _sections(version) if element is None else section["elements"]
    objet = section if element is None else element
    i = liste.index(objet)
    j = i + sens
    if 0 <= j < len(liste):
        liste[i], liste[j] = liste[j], liste[i]
        version.save()


def renommer_section(version: VersionGabarit, section_id: str, titre: str) -> None:
    section, _ = trouver(version, section_id)
    section["titre"] = titre.strip()[:80] or section["titre"]
    version.save()


# --- Planification et assignation (spec 10.2) ----------------------------------------------


def attendus(version: VersionGabarit, engin: Engin | None) -> dict:
    """Quantités attendues figées : celles de la dotation de l'engin quand l'élément y est lié."""
    dotation = {}
    if engin is not None:
        for ligne in materiel.dotation(engin):
            dotation[ligne.article.pk] = dotation.get(ligne.article.pk, 0) + ligne.quantite
    resultat = {}
    for e in version.elements():
        if e["type"] == TypeElement.QUANTITE:
            article = e.get("article")
            resultat[e["id"]] = dotation.get(int(article), e.get("attendu", 0)) if article else e.get("attendu", 0)
    return resultat


def _engins(planification: Planification):
    if planification.engin_id:
        return [planification.engin] if planification.engin.statut != StatutEngin.REFORME else []
    engins = Engin.objects.filter(cis=planification.cis).exclude(statut=StatutEngin.REFORME)
    if planification.gabarit.type_engin_id:
        engins = engins.filter(type_id=planification.gabarit.type_engin_id)
    return list(engins)


def assigne(creneau: Creneau | None, engin: Engin | None, fonction: str):
    if creneau is None:
        return None
    affectations = AffectationGarde.objects.filter(creneau=creneau, poste__fonction=fonction).select_related("agent")
    if engin is not None:
        affectations = affectations.filter(engin=engin)
    affectation = affectations.order_by("poste__ordre").first()
    return affectation.agent if affectation else None


def postes_tenus(agent, creneaux_ids) -> set[tuple[int, int | None, str]]:
    """(créneau, engin, fonction) de chaque poste que l'agent tient sur ces créneaux."""
    if agent is None:
        return set()
    return set(
        AffectationGarde.objects.filter(agent=agent, creneau_id__in=creneaux_ids).values_list(
            "creneau_id", "engin_id", "poste__fonction"
        )
    )


def fiche_de_l_agent(fiche: Fiche, agent, postes: set | None = None) -> bool:
    """La fiche revient-elle à l'agent ?

    Sur une garde, c'est la feuille de garde qui décide : l'agent qui tient le poste de la
    partie sur cet engin (tous les postes de l'engin si la partie n'en vise aucun). Un échange
    de poste après la création de la fiche est donc pris en compte. Hors garde (vérification
    ponctuelle), la fiche revient à celui à qui elle est assignée.
    """
    if agent is None:
        return False
    if fiche.creneau_id is None:
        return fiche.assignee_a_id == agent.pk
    if postes is None:
        postes = postes_tenus(agent, [fiche.creneau_id])
    fonction = fiche.fonction
    return any(
        creneau == fiche.creneau_id
        and (fiche.engin_id is None or engin == fiche.engin_id)
        and (not fonction or tenue == fonction)
        for creneau, engin, tenue in postes
    )


# --- Qui peut faire une vérification ---------------------------------------------------------

# Fonctions de poste qui qualifient pour une partie : la partie conducteur demande d'être
# conducteur sur ce type d'engin ; une partie équipier (cellule, matériel) se fait depuis le
# poste d'équipier « ou au-dessus » (chef d'équipe, chef d'agrès).
FONCTIONS_QUALIFIANTES = {
    Fonction.CONDUCTEUR: (Fonction.CONDUCTEUR,),
    Fonction.EQUIPIER: (Fonction.EQUIPIER, Fonction.CHEF_EQUIPE, Fonction.CHEF_AGRES),
    Fonction.CHEF_EQUIPE: (Fonction.CHEF_EQUIPE, Fonction.CHEF_AGRES),
    Fonction.CHEF_AGRES: (Fonction.CHEF_AGRES,),
}


@dataclass(frozen=True)
class DroitSaisie:
    """Réponse à « cet agent peut-il remplir cette fiche maintenant ? », avec le motif d'un refus."""

    autorise: bool
    motif: str = ""

    def __bool__(self):
        return self.autorise


def creneaux_en_cours(cis_id: int, instant: datetime) -> list[Creneau]:
    """Les gardes publiées du CIS qui couvrent l'instant (jour, nuit ou 24 h)."""
    return list(
        Creneau.objects.filter(
            planning__cis_id=cis_id, planning__etat=Planning.Etat.PUBLIE, debut__lte=instant, fin__gt=instant
        ).order_by("debut")
    )


def garde_de_l_agent(agent, cis_id: int, instant: datetime | None = None) -> Creneau | None:
    """La garde que l'agent tient en ce moment dans ce CIS, d'après la feuille de garde."""
    if agent is None:
        return None
    instant = instant or timezone.now()
    ids = [c.pk for c in creneaux_en_cours(cis_id, instant)]
    if not ids:
        return None
    affectation = (
        AffectationGarde.objects.filter(agent=agent, creneau_id__in=ids, debut__lte=instant, fin__gt=instant)
        .select_related("creneau")
        .first()
    )
    return affectation.creneau if affectation else None


def postes_qualifiants(type_engin_id: int, fonction: str, postes: list | None = None) -> list:
    """Les postes d'armement du type d'engin depuis lesquels on peut faire cette partie.

    `postes` : tous les postes du type, déjà chargés (évite de les relire pour chaque partie).
    """
    from kazern.materiel.models import PosteArmement

    if postes is None:
        postes = list(
            PosteArmement.objects.filter(type_engin_id=type_engin_id)
            .select_related("type_engin")
            .prefetch_related("competences", "titres")
            .order_by("ordre")
        )
    voulues = FONCTIONS_QUALIFIANTES.get(fonction)
    if voulues:
        return [p for p in postes if p.fonction in voulues]
    return postes


def droit_de_saisie(
    agent, *, cis_id: int, engin: Engin | None, fonction: str = "", instant=None, memo: dict | None = None
) -> DroitSaisie:
    """Seuls les agents de garde au moment de la vérification la font, chacun selon sa formation.

    1. L'agent est sur la feuille de garde d'une garde en cours du CIS (jour, nuit ou 24 h).
    2. Il est éligible, à cet instant, à au moins un poste de ce type d'engin qui qualifie pour
       la partie (compétences, titres et aptitude, par le moteur d'éligibilité). Un équipier VSAV
       vérifie donc un VSAV, pas un CCF.

    `memo` (un dict par requête) garde la garde, le contexte d'éligibilité de l'agent et les verdicts
    par poste : une page qui teste plusieurs engins ne recharge pas tout pour chacun.
    """
    from kazern.competences.eligibilite import evaluer
    from kazern.competences.selectors import charger_contextes, charger_regles
    from kazern.planning.selectors import exigence_du_poste

    if agent is None:
        return DroitSaisie(False, "Votre compte n'est rattaché à aucun agent du centre.")
    memo = {} if memo is None else memo
    instant = memo.setdefault("instant", instant or timezone.now())
    cle_garde = ("garde", agent.pk, cis_id)
    if cle_garde not in memo:
        memo[cle_garde] = garde_de_l_agent(agent, cis_id, instant)
    if memo[cle_garde] is None:
        return DroitSaisie(False, "Vous n'êtes pas de garde en ce moment dans ce centre.")
    if engin is None:
        return DroitSaisie(True)
    cle_postes = ("postes", cis_id)
    if cle_postes not in memo:
        # Les postes de tous les types d'engins du centre, en 3 requêtes pour toute la page.
        from kazern.materiel.models import PosteArmement

        par_type = {}
        for p in (
            PosteArmement.objects.filter(type_engin_id__in=Engin.objects.filter(cis_id=cis_id).values("type_id"))
            .select_related("type_engin")
            .prefetch_related("competences", "titres")
            .order_by("ordre")
        ):
            par_type.setdefault(p.type_engin_id, []).append(p)
        memo[cle_postes] = par_type
    postes = list(postes_qualifiants(engin.type_id, fonction, memo[cle_postes].get(engin.type_id, [])))
    if not postes:
        return DroitSaisie(False, "Aucun poste qualifiant n'est défini pour cette partie de l'engin.")
    cle_contexte = ("contexte", agent.pk)
    if cle_contexte not in memo:
        memo[cle_contexte] = (charger_regles(agent.sdis_id), charger_contextes([agent.id], instant, instant)[agent.id])
    regles, contexte = memo[cle_contexte]
    motifs = []
    # Le motif affiché est celui du poste le plus proche de la partie (l'équipier pour la cellule).
    postes.sort(key=lambda p: p.fonction != fonction)
    for poste in postes:
        cle_verdict = ("verdict", agent.pk, poste.pk)
        if cle_verdict not in memo:
            memo[cle_verdict] = evaluer(contexte, exigence_du_poste(poste), instant, instant, regles)
        verdict = memo[cle_verdict]
        if verdict:
            return DroitSaisie(True)
        motifs.append(f"{poste.libelle} : {verdict.motifs[0]}" if verdict.motifs else poste.libelle)
    return DroitSaisie(False, f"Vous n'êtes pas qualifié pour cette partie du {engin.type.code} ({motifs[0]}).")


def reassigner(fiche: Fiche) -> Fiche:
    """Aligne l'assignation d'une fiche à faire sur la feuille de garde du moment."""
    if fiche.statut != Fiche.Statut.A_FAIRE or fiche.creneau_id is None:
        return fiche
    agent = assigne(fiche.creneau, fiche.engin, fiche.fonction)
    if (agent.pk if agent else None) != fiche.assignee_a_id:
        fiche.assignee_a = agent
        fiche.save(update_fields=["assignee_a"])
    return fiche


def reassigner_lot(fiches) -> None:
    """Comme `reassigner`, pour une liste de fiches : une seule requête sur la feuille de garde."""
    concernees = [f for f in fiches if f.statut == Fiche.Statut.A_FAIRE and f.creneau_id]
    if not concernees:
        return
    affectations = (
        AffectationGarde.objects.filter(creneau_id__in={f.creneau_id for f in concernees})
        .select_related("poste")
        .order_by("poste__ordre", "pk")
    )
    premier = {}
    for a in affectations:
        for cle in ((a.creneau_id, a.poste.fonction, a.engin_id), (a.creneau_id, a.poste.fonction, None)):
            premier.setdefault(cle, a.agent_id)
    for f in concernees:
        agent_id = premier.get((f.creneau_id, f.fonction, f.engin_id))
        if agent_id != f.assignee_a_id:
            f.assignee_a_id = agent_id
            f.save(update_fields=["assignee_a"])


def creneau_en_cours(cis, instant: datetime) -> Creneau | None:
    return (
        Creneau.objects.filter(
            planning__cis=cis, planning__etat=Planning.Etat.PUBLIE, debut__lte=instant, fin__gt=instant
        )
        .order_by("debut")
        .first()
    )


def _du_jour(planification: Planification, jour: date) -> bool:
    p = planification.periodicite
    return (
        p == Periodicite.QUOTIDIENNE
        or (p == Periodicite.HEBDOMADAIRE and jour.weekday() == planification.jour_semaine)
        or (p == Periodicite.MENSUELLE and jour.day == planification.jour_mois)
        or (p == Periodicite.PONCTUELLE and jour == planification.date_ponctuelle)
    )


def _creer_fiche(planification, version, engin, jour, debut, creneau, existantes=None) -> tuple[Fiche | None, bool]:
    """Crée la fiche si elle manque. `existantes` (clés déjà en base) évite une requête par fiche."""
    cle = (planification.pk, engin.pk if engin else None, creneau.pk if creneau else None)
    if existantes is not None and cle in existantes:
        return None, False
    fiche, creee = Fiche.objects.get_or_create(
        planification=planification,
        engin=engin,
        prevue_le=jour,
        creneau=creneau,
        defaults={
            "version": version,
            "cis": planification.cis,
            "echeance": debut + timedelta(hours=planification.delai_heures),
            "assignee_a": assigne(creneau, engin, planification.fonction),
            "attendus": attendus(version, engin),
        },
    )
    if existantes is not None:
        existantes.add(cle)
    return fiche, creee


def planifier(jour: date | None = None, cis=None) -> int:
    """Crée les fiches attendues du jour. Rejouable : une fiche n'est jamais créée deux fois.

    Appelé à chaque ouverture de « Mes vérifications » : quand tout existe déjà, il ne coûte
    qu'un nombre fixe de requêtes (planifications, versions, engins, créneaux, fiches existantes).
    """
    jour = jour or timezone.localdate()
    planifications = list(
        Planification.objects.filter(actif=True, gabarit__actif=True).select_related("gabarit", "cis", "engin")
    )
    if cis is not None:
        planifications = [p for p in planifications if p.cis_id == cis.pk]
    if not planifications:
        return 0
    cis_ids = {p.cis_id for p in planifications}
    versions = {}
    for v in VersionGabarit.objects.filter(
        gabarit_id__in={p.gabarit_id for p in planifications}, publiee_le__isnull=False
    ).order_by("gabarit_id", "-numero"):
        versions.setdefault(v.gabarit_id, v)
    engins_par_cis = {}
    for e in Engin.objects.filter(cis_id__in=cis_ids).exclude(statut=StatutEngin.REFORME).select_related("type"):
        engins_par_cis.setdefault(e.cis_id, []).append(e)
    creneaux_par_cis = {}
    if any(p.periodicite == Periodicite.PRISE_DE_GARDE for p in planifications):
        for c in (
            Creneau.objects.filter(
                planning__cis_id__in=cis_ids,
                planning__etat=Planning.Etat.PUBLIE,
                debut__gte=instant_local(jour, time.min),
                debut__lt=instant_local(jour + timedelta(days=1), time.min),
            )
            .select_related("planning")
            .prefetch_related("engins")
        ):
            creneaux_par_cis.setdefault(c.planning.cis_id, []).append(c)
    existantes = set(
        Fiche.objects.filter(planification__in=planifications, prevue_le=jour).values_list(
            "planification_id", "engin_id", "creneau_id"
        )
    )
    creees = 0
    for planification in planifications:
        version = versions.get(planification.gabarit_id)
        if version is None:
            continue
        if planification.engin_id:
            engins = [planification.engin] if planification.engin.statut != StatutEngin.REFORME else []
        else:
            engins = [
                e
                for e in engins_par_cis.get(planification.cis_id, [])
                if not planification.gabarit.type_engin_id or e.type_id == planification.gabarit.type_engin_id
            ]
        if planification.periodicite == Periodicite.PRISE_DE_GARDE:
            for creneau in creneaux_par_cis.get(planification.cis_id, []):
                armes = {e.pk for e in creneau.engins.all()}
                for engin in engins:
                    if armes and engin.pk not in armes:
                        continue
                    creees += _creer_fiche(planification, version, engin, jour, creneau.debut, creneau, existantes)[1]
        elif _du_jour(planification, jour):
            debut = instant_local(jour, HEURE_DEFAUT)
            creneau = creneau_en_cours(planification.cis, debut)
            for engin in engins or [None]:
                creees += _creer_fiche(planification, version, engin, jour, debut, creneau, existantes)[1]
    return creees


def fiche_ponctuelle(engin: Engin, *, gabarit: Gabarit | None = None, par=None, motif="") -> Fiche:
    """Vérification à la demande (après intervention, accès par QR) sur la dernière version publiée."""
    gabarit = gabarit or gabarit_pour(engin)
    if gabarit is None:
        raise ValidationError("Aucun gabarit publié pour ce type d'engin.")
    version = gabarit.version_publiee()
    maintenant = timezone.now()
    agent = getattr(par, "agent", None) if par is not None else None
    if version is None:
        raise ValidationError("Aucun gabarit publié pour ce type d'engin.")
    fiche = Fiche(
        version=version,
        cis=engin.cis,
        engin=engin,
        prevue_le=timezone.localdate(),
        echeance=maintenant + timedelta(hours=2),
        assignee_a=agent,
    )
    _verifier_gabarit(version, fiche, nouvelle=True)
    fiche.attendus = attendus(version, engin)
    fiche.save()
    return fiche


def gabarit_pour(engin: Engin, periodicite: str | None = None) -> Gabarit | None:
    gabarits = Gabarit.objects.filter(
        Q(cis=engin.cis) | Q(cis__isnull=True),
        sdis_id=engin.cis.groupement.sdis_id,
        type_engin_id=engin.type_id,
        actif=True,
        versions__publiee_le__isnull=False,
    ).distinct()
    if periodicite:
        prefere = gabarits.filter(planifications__periodicite=periodicite).first()
        if prefere:
            return prefere
    return gabarits.order_by("cis_id", "nom").first()


def fiches_du_moment(engin: Engin) -> list[Fiche]:
    """Les fiches à faire pour cet engin aujourd'hui (une par partie), les plus urgentes d'abord."""
    return list(
        Fiche.objects.filter(engin=engin, statut=Fiche.Statut.A_FAIRE, prevue_le__lte=timezone.localdate())
        .select_related("planification", "version__gabarit", "cis")
        .order_by("echeance")
    )


def actualiser_version(fiche: Fiche) -> Fiche:
    """Une fiche pas encore commencée prend la dernière version publiée de son gabarit."""
    if fiche.statut != Fiche.Statut.A_FAIRE or fiche.reponses:
        return fiche
    derniere = fiche.version.gabarit.version_publiee()
    if derniere and derniere.pk != fiche.version_id:
        if en_attente_de_validation().filter(fiche=fiche).exists():
            return fiche  # la saisie qui attend le chef de garde porte sur la version actuelle
        fiche.version = derniere
        fiche.attendus = attendus(derniere, fiche.engin)
        fiche.save(update_fields=["version", "attendus"])
    return fiche


# --- Évaluation des réponses -------------------------------------------------------------


@dataclass
class Evaluation:
    non_conformes: list[dict] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)

    @property
    def critiques(self) -> list[dict]:
        return [e for e in self.non_conformes if e.get("critique")]


def _nombre(valeur) -> Decimal | None:
    if valeur in (None, ""):
        return None
    try:
        return Decimal(str(valeur).replace(",", "."))
    except InvalidOperation:
        return None


def evaluer(version: VersionGabarit, reponses: dict, attendus_fiche: dict) -> Evaluation:
    resultat = Evaluation()
    for e in version.elements():
        r = reponses.get(e["id"]) or {}
        t = e["type"]
        if t == TypeElement.ETAT:
            if r.get("etat") not in ("ok", "nok", "na"):
                resultat.erreurs.append(f"« {e['libelle']} » n'est pas renseigné.")
            elif r["etat"] == "nok":
                resultat.non_conformes.append(e)
        elif t == TypeElement.QUANTITE:
            constate = _nombre(r.get("valeur"))
            if constate is None:
                resultat.erreurs.append(f"« {e['libelle']} » : quantité constatée manquante.")
            elif constate < Decimal(attendus_fiche.get(e["id"], e.get("attendu", 0)) or 0):
                resultat.non_conformes.append(e)
        elif t == TypeElement.VALEUR:
            valeur = _nombre(r.get("valeur"))
            if valeur is None:
                resultat.erreurs.append(f"« {e['libelle']} » : valeur manquante.")
            elif (e.get("min") is not None and valeur < Decimal(str(e["min"]))) or (
                e.get("max") is not None and valeur > Decimal(str(e["max"]))
            ):
                resultat.non_conformes.append(e)
    return resultat


def ecart(element: dict, reponse: dict, attendus_fiche: dict) -> str:
    t = element["type"]
    if t == TypeElement.QUANTITE:
        return f"{reponse.get('valeur')} constaté(s) pour {attendus_fiche.get(element['id'], element.get('attendu'))}"
    if t == TypeElement.VALEUR:
        bornes = " – ".join(str(element[b]) for b in ("min", "max") if element.get(b) is not None)
        return f"{reponse.get('valeur')} {element.get('unite', '')} (attendu {bornes})".strip()
    return "Non conforme"


# --- Synchronisation (spec 10.3, 21.5) -----------------------------------------------------


@dataclass
class ResultatSynchro:
    etat: str  # enregistree | deja | conflit | a_valider
    fiche: Fiche


def _decoder_image(data_url: str, taille_max: int) -> tuple[bytes, str] | None:
    if not data_url or not data_url.startswith("data:image/") or ";base64," not in data_url:
        return None
    entete, contenu = data_url.split(";base64,", 1)
    extension = entete.removeprefix("data:image/").split("+")[0]
    if extension not in ("png", "jpeg", "jpg", "webp"):
        return None
    try:
        octets = base64.b64decode(contenu, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(octets) > taille_max:
        raise ValidationError("Image trop lourde.")
    return octets, "jpg" if extension == "jpeg" else extension


def _instant(valeur) -> datetime | None:
    instant = parse_datetime(valeur) if isinstance(valeur, str) else None
    if instant is not None and timezone.is_naive(instant):
        instant = timezone.make_aware(instant)
    return instant


def _empreinte_saisie(donnees: dict) -> str:
    """Empreinte du contenu reçu, indépendante de l'ordre des clés JSON."""
    try:
        contenu = json.dumps(donnees, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Données de saisie invalides.") from exc
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()


def _verrouiller_saisie(saisie, uid):
    """Sérialise les UUID même lorsqu'aucune fiche n'existe encore (PostgreSQL)."""
    cles = sorted(
        {
            int.from_bytes(hashlib.sha256(f"kp:{genre}:{valeur}".encode()).digest()[:8], "big", signed=True)
            for genre, valeur in (("saisie", saisie), ("fiche", uid))
        }
    )
    with connection.cursor() as curseur:
        for cle in cles:
            curseur.execute("SELECT pg_advisory_xact_lock(%s)", [cle])


def _autoriser_saisie(fiche, par, peut_saisir, signee_le=None, *, deja_recue=False) -> bool:
    """Refuse la saisie, ou dit si elle est arrivée après la garde pendant laquelle elle a été signée.

    L'heure de signature vient de l'appareil : elle ne suffit jamais à enregistrer la fiche. La feuille
    de garde et l'éligibilité à cette heure, relues ici, ouvrent seulement la voie à une validation
    par le chef de garde (T41), jusqu'à `DELAI_RECEPTION` après la fin de la garde. Une saisie déjà
    reçue à temps (`deja_recue`) garde sa réponse si l'appareil la renvoie plus tard.
    """
    refus = ValidationError("Saisie inconnue, non autorisée ou incompatible.")
    if fiche.cis_id not in cis_accessibles(par):
        raise refus
    maintenant = timezone.now()
    agent = getattr(par, "agent", None)
    garde = garde_de_l_agent(agent, fiche.cis_id, signee_le) if signee_le and signee_le <= maintenant else None
    if peut_saisir(fiche):
        if garde is None or garde.fin > maintenant:
            return False
        # L'agent est de garde, mais la fiche date d'une garde finie : sans objet s'il a enchaîné.
        actuelle = garde_de_l_agent(agent, fiche.cis_id, maintenant)
        if actuelle is None or actuelle.debut <= garde.fin:
            return False
    elif garde is None or not droit_de_saisie(
        agent, cis_id=fiche.cis_id, engin=fiche.engin, fonction=fiche.fonction, instant=signee_le
    ):
        raise refus
    if not deja_recue and maintenant > garde.fin + DELAI_RECEPTION:
        heures = defaut("verifications.delai_reception_heures")
        raise ValidationError(f"Reçue plus de {heures} h après la fin de votre garde, elle n'est plus acceptée.")
    return True


def _verifier_gabarit(version, fiche, *, nouvelle=False):
    gabarit = version.gabarit
    type_incompatible = gabarit.type_engin_id is not None and (
        not fiche.engin_id or gabarit.type_engin_id != fiche.engin.type_id
    )
    if nouvelle:
        derniere = gabarit.version_publiee()
        if (
            not gabarit.actif
            or not fiche.engin_id
            or gabarit.type_engin_id != fiche.engin.type_id
            or derniere is None
            or derniere.pk != version.pk
        ):
            raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
    if (
        gabarit.sdis_id != fiche.cis.groupement.sdis_id
        or gabarit.cis_id not in (None, fiche.cis_id)
        or (fiche.engin_id and fiche.engin.cis_id != fiche.cis_id)
        or type_incompatible
    ):
        raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")


@transaction.atomic
def synchroniser(donnees: dict, par, *, peut_saisir, validee: bool = False) -> ResultatSynchro:
    """Autorise chaque réception avant toute réponse, même en cas de rejeu.

    `validee` : un chef a déjà décidé (voir `arbitrer`), la saisie n'a plus à être soumise à validation.
    """
    try:
        saisie = uuid.UUID(str(donnees.get("saisie")))
        uid = uuid.UUID(str(donnees.get("fiche")))
        version_id = int(donnees.get("version"))
        engin_id = int(donnees["engin"]) if donnees.get("engin") is not None else None
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValidationError("Identifiants de saisie invalides.") from exc

    signee_le = None if validee else _instant(donnees.get("fin"))
    empreinte = _empreinte_saisie(donnees)
    _verrouiller_saisie(saisie, uid)
    deja = Fiche.objects.filter(saisie_uid=saisie).first()
    conflit = Conflit.objects.filter(saisie_uid=saisie).select_related("fiche").first()
    if deja is not None or conflit is not None:
        cible = deja if deja is not None else conflit.fiche
        auteur_id = deja.auteur_id if deja is not None else conflit.auteur_id
        _autoriser_saisie(cible, par, peut_saisir, signee_le, deja_recue=True)
        if auteur_id != par.pk or cible.uid != uid:
            raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
        ancienne = deja.empreinte_saisie if deja is not None else _empreinte_saisie(conflit.donnees)
        if not ancienne or ancienne != empreinte:
            raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
        if deja is not None:
            return ResultatSynchro("deja", cible)
        return ResultatSynchro("a_valider" if conflit.motif == Conflit.Motif.HORS_GARDE else "conflit", cible)

    version = VersionGabarit.objects.select_related("gabarit").filter(pk=version_id, publiee_le__isnull=False).first()
    if version is None:
        raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
    fiche = Fiche.objects.select_for_update(of=("self",)).filter(uid=uid).order_by().first()
    nouvelle = fiche is None
    if nouvelle:
        engin = Engin.objects.select_related("cis__groupement", "type").filter(pk=engin_id).first()
        if engin is None:
            raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
        fiche = Fiche(
            uid=uid,
            version=version,
            cis=engin.cis,
            engin=engin,
            prevue_le=timezone.localdate(),
            attendus={},
        )
    tardive = _autoriser_saisie(fiche, par, peut_saisir, signee_le)
    _verifier_gabarit(version, fiche, nouvelle=nouvelle)
    if (
        version.pk != fiche.version_id
        or ("engin" in donnees and engin_id != fiche.engin_id)
        or fiche.statut == Fiche.Statut.ANNULEE
    ):
        raise ValidationError("Saisie inconnue, non autorisée ou incompatible.")
    if nouvelle:
        fiche.attendus = attendus(version, fiche.engin)

    reponses = donnees.get("reponses") or {}
    if not isinstance(reponses, dict):
        raise ValidationError("Réponses invalides.")
    identifiants = {e["id"] for e in version.elements()}
    reponses = {
        k: {c: str(v)[:500] for c, v in r.items() if c in ("etat", "valeur", "commentaire")}
        for k, r in reponses.items()
        if k in identifiants and isinstance(r, dict)
    }
    evaluation = evaluer(version, reponses, fiche.attendus)
    if evaluation.erreurs:
        raise ValidationError(evaluation.erreurs)
    signature = _decoder_image(donnees.get("signature", ""), TAILLE_MAX_SIGNATURE)
    if signature is None:
        raise ValidationError("La fiche doit être signée.")

    if tardive:
        return _mettre_en_attente(fiche, saisie, donnees, par, signee_le, evaluation, nouvelle=nouvelle)

    if fiche.statut == Fiche.Statut.SIGNEE:
        conflit = Conflit.objects.create(fiche=fiche, saisie_uid=saisie, donnees=donnees, auteur=par)
        notifier(
            materiel.chefs_de_garde(fiche.cis),
            "Vérification en double à arbitrer",
            f"{fiche} a reçu une seconde saisie alors qu'elle était déjà signée.",
            categorie="verification",
            lien=reverse("verifications:conflits") + f"?cis={fiche.cis_id}",
            cle_unicite=f"conflit:{conflit.pk}",
            push=False,
            cis=fiche.cis,
        )
        return ResultatSynchro("conflit", fiche)

    maintenant = timezone.now()
    fiche.saisie_uid = saisie
    fiche.empreinte_saisie = empreinte
    fiche.reponses = reponses
    fiche.auteur = par
    fiche.debut = _instant(donnees.get("debut")) or maintenant
    fiche.fin = min(_instant(donnees.get("fin")) or maintenant, maintenant)
    geo = donnees.get("geo") or []
    if isinstance(geo, list) and len(geo) == 2:
        fiche.latitude, fiche.longitude = (_nombre(round(float(g), 6)) for g in geo)
    fiche.signature = donnees["signature"]
    fiche.hors_ligne = bool(donnees.get("hors_ligne"))
    fiche.nb_non_conformes = len(evaluation.non_conformes)
    fiche.statut = Fiche.Statut.SIGNEE
    fiche.signee_le = maintenant
    fiche.save()
    photos = donnees.get("photos") or {}
    for element_id, data_url in photos.items() if isinstance(photos, dict) else ():
        if element_id not in identifiants:
            continue
        image = _decoder_image(data_url, TAILLE_MAX_PHOTO)
        if image:
            photo = PhotoFiche(fiche=fiche, element=element_id)
            photo.image.save(f"{fiche.uid}-{element_id}.{image[1]}", ContentFile(image[0]), save=True)
    journaliser(
        EvenementAudit.Action.CREATION, acteur=par, objet=fiche, apres={"non_conformes": fiche.nb_non_conformes}
    )
    suites(fiche, evaluation)
    return ResultatSynchro("enregistree", fiche)


def _mettre_en_attente(fiche, saisie, donnees, par, signee_le, evaluation, *, nouvelle) -> ResultatSynchro:
    """Saisie reçue après la garde : conservée et signalée au chef de garde, rien n'est enregistré d'office."""
    if nouvelle:
        fiche.prevue_le = timezone.localdate(signee_le)
        fiche.save()
    attente = Conflit.objects.create(
        fiche=fiche,
        saisie_uid=saisie,
        donnees=donnees,
        auteur=par,
        motif=Conflit.Motif.HORS_GARDE,
        fiche_creee=fiche if nouvelle else None,  # annulée avec la saisie si le chef la refuse
    )
    nok = len(evaluation.non_conformes)
    notifier(
        [u for u in materiel.chefs_de_garde(fiche.cis) if u.pk != par.pk],
        "Vérification reçue après la garde, à valider",
        f"{fiche} : signée par {par} le {timezone.localtime(signee_le):%d/%m à %H:%M}, reçue après sa garde. "
        + (f"{nok} non-conformité(s) relevée(s). " if nok else "")
        + "Elle ne compte pas tant qu'un chef de garde ne l'a pas validée.",
        categorie="verification",
        lien=reverse("verifications:conflits") + f"?cis={fiche.cis_id}",
        critique=bool(evaluation.critiques),
        cle_unicite=f"hors-garde:{attente.pk}",
        cis=fiche.cis,
    )
    return ResultatSynchro("a_valider", fiche)


# --- Suites des non-conformités (spec 10.4) -----------------------------------------------


def suites(fiche: Fiche, evaluation: Evaluation | None = None) -> list[Anomalie]:
    evaluation = evaluation or evaluer(fiche.version, fiche.reponses, fiche.attendus)
    lien = reverse("verifications:fiche", args=[fiche.uid])
    anomalies = []
    for e in evaluation.non_conformes:
        reponse = fiche.reponses.get(e["id"], {})
        commentaire = reponse.get("commentaire", "")
        anomalies.append(
            materiel.creer_anomalie(
                fiche.cis,
                f"{fiche.engin.indicatif + ' — ' if fiche.engin else ''}{e['libelle']}",
                origine=Anomalie.Origine.VERIFICATION,
                reference=f"{fiche.uid}:{e['id']}",
                priorite=Anomalie.Priorite.CRITIQUE if e.get("critique") else Anomalie.Priorite.NORMALE,
                description=f"{ecart(e, reponse, fiche.attendus)}{' — ' + commentaire if commentaire else ''}",
                engin=fiche.engin,
                article=None,
                par=fiche.auteur,
            )
        )
    if evaluation.critiques and fiche.engin is not None:
        libelles = ", ".join(e["libelle"] for e in evaluation.critiques)
        materiel.proposer_indisponibilite(fiche.engin, f"Vérification : {libelles} non conforme", lien=lien)
    return anomalies


# --- Suivi et relances (spec 10.5) ---------------------------------------------------------


@dataclass
class LigneSuivi:
    engin: Engin | None
    attendues: int = 0
    realisees: int = 0
    en_retard: int = 0
    non_conformes: int = 0

    @property
    def taux(self) -> int:
        return round(100 * self.realisees / self.attendues) if self.attendues else 100


def suivi(cis, debut: date, fin: date) -> list[LigneSuivi]:
    maintenant = timezone.now()
    lignes: dict[int | None, LigneSuivi] = {}
    for engin in Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME):
        lignes[engin.pk] = LigneSuivi(engin)
    fiches = Fiche.objects.filter(cis=cis, prevue_le__range=(debut, fin)).exclude(statut=Fiche.Statut.ANNULEE)
    for f in fiches.only("engin_id", "statut", "echeance", "nb_non_conformes"):
        ligne = lignes.setdefault(f.engin_id, LigneSuivi(None))
        ligne.attendues += 1
        ligne.realisees += f.statut == Fiche.Statut.SIGNEE
        ligne.en_retard += f.en_retard(maintenant)
        ligne.non_conformes += f.nb_non_conformes
    return list(lignes.values())


def relancer(maintenant: datetime | None = None) -> int:
    """Tâche planifiée : relance l'assigné à l'échéance, puis le chef de garde deux heures après."""
    maintenant = maintenant or timezone.now()
    envoyees = 0
    en_retard = Fiche.objects.filter(
        statut=Fiche.Statut.A_FAIRE,
        echeance__lt=maintenant,
        relances__lt=2,
        prevue_le__gte=maintenant.date() - timedelta(days=2),
    )
    # Une saisie attend déjà le chef de garde : relancer l'agent n'aurait pas de sens.
    en_retard = en_retard.exclude(pk__in=en_attente_de_validation()).select_related(
        "engin", "cis__groupement", "assignee_a__utilisateur", "version__gabarit"
    )
    for fiche in en_retard:
        lien = reverse("verifications:saisie", args=[fiche.uid])
        if fiche.relances == 0:
            destinataires = [fiche.assignee_a.utilisateur] if fiche.assignee_a and fiche.assignee_a.utilisateur else []
            destinataires = destinataires or materiel.chefs_de_garde(fiche.cis)
            titre = f"Vérification à faire : {fiche.engin or fiche.version.gabarit}"
        elif fiche.echeance + timedelta(hours=2) < maintenant:
            destinataires = materiel.chefs_de_garde(fiche.cis)
            titre = f"Vérification en retard : {fiche.engin or fiche.version.gabarit}"
        else:
            continue
        envoyees += len(
            notifier(
                destinataires,
                titre,
                f"{fiche.version.gabarit.nom} prévue le {fiche.prevue_le:%d/%m}, attendue avant "
                f"{timezone.localtime(fiche.echeance):%H:%M}.",
                categorie="verification",
                lien=lien,
                cle_unicite=f"relance-verif:{fiche.pk}:{fiche.relances}",
                cis=fiche.cis,
            )
        )
        Fiche.objects.filter(pk=fiche.pk).update(relances=fiche.relances + 1)
    return envoyees


@transaction.atomic
def arbitrer(conflit: Conflit, decision: str, par) -> Conflit:
    """Décision du chef sur une saisie conservée : doublon (écarter, ajouter) ou hors garde (valider, refuser)."""
    conflit = Conflit.objects.select_for_update(of=("self",)).get(pk=conflit.pk)
    if not a_role(par, (Role.CHEF_GARDE, Role.REFERENT_MATERIEL, Role.ADMINISTRATEUR), conflit.fiche.cis_id):
        raise ValidationError("Arbitrage hors périmètre.")
    if conflit.statut != Conflit.Statut.A_ARBITRER:
        raise ValidationError("Cette saisie a déjà reçu une décision.")
    if conflit.motif == Conflit.Motif.HORS_GARDE:
        _decider_hors_garde(conflit, decision, par)
    elif decision == Conflit.Statut.AJOUTEE:
        conflit.fiche_creee = _enregistrer_saisie(conflit, distincte=True)
    elif decision != Conflit.Statut.ECARTEE:
        raise ValidationError("Décision inconnue.")
    conflit.statut = decision
    conflit.arbitre_par = par
    conflit.arbitre_le = timezone.now()
    conflit.save()
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=par,
        objet=conflit.fiche,
        apres={"saisie": str(conflit.saisie_uid), "motif": conflit.motif, "decision": decision},
    )
    return conflit


def en_attente_de_validation():
    """Clés des fiches dont une saisie, reçue après la garde, attend le chef de garde."""
    return Conflit.objects.filter(motif=Conflit.Motif.HORS_GARDE, statut=Conflit.Statut.A_ARBITRER).values("fiche_id")


def _decider_hors_garde(conflit: Conflit, decision: str, par) -> None:
    """Seul un chef de garde décide, et jamais pour sa propre saisie."""
    fiche = Fiche.objects.select_for_update(of=("self",)).get(pk=conflit.fiche_id)
    if not a_role(par, (Role.CHEF_GARDE,), fiche.cis_id):
        raise ValidationError("Seul un chef de garde du centre valide une fiche reçue après la garde.")
    if conflit.auteur_id == par.pk:
        raise ValidationError("Vous avez signé cette fiche : un autre chef de garde doit la valider.")
    if decision == Conflit.Statut.VALIDEE:
        # Entre-temps, un collègue a pu faire la vérification : les deux fiches sont alors gardées.
        conflit.fiche_creee = _enregistrer_saisie(conflit, distincte=fiche.statut != Fiche.Statut.A_FAIRE)
    elif decision == Conflit.Statut.REFUSEE:
        if conflit.fiche_creee_id == fiche.pk and fiche.statut == Fiche.Statut.A_FAIRE:
            fiche.statut = Fiche.Statut.ANNULEE
            fiche.save(update_fields=["statut"])
    else:
        raise ValidationError("Décision inconnue.")
    notifier(
        [conflit.auteur],
        f"Vérification {'validée' if decision == Conflit.Statut.VALIDEE else 'refusée'} par le chef de garde",
        f"{fiche} : votre saisie, reçue après votre garde, a été "
        f"{'validée et enregistrée' if decision == Conflit.Statut.VALIDEE else 'refusée'} par {par}.",
        categorie="verification",
        lien=reverse("verifications:fiche", args=[(conflit.fiche_creee or fiche).uid]),
        cle_unicite=f"hors-garde-decision:{conflit.pk}",
        cis=fiche.cis,
    )


def _enregistrer_saisie(conflit: Conflit, *, distincte: bool) -> Fiche:
    """Enregistre la saisie conservée, sur sa fiche ou sur une fiche distincte."""
    origine = conflit.fiche
    donnees = dict(conflit.donnees)
    if str(donnees.get("version")) != str(origine.version_id):
        raise ValidationError("La version de la saisie diffère de la fiche : arbitrage manuel nécessaire.")
    cible = origine
    if distincte:
        cible = Fiche.objects.create(
            version=origine.version,
            cis=origine.cis,
            engin=origine.engin,
            prevue_le=origine.prevue_le,
            attendus=origine.attendus,
        )
    # La clé d'origine reste celle du conflit ; la fiche enregistrée reçoit sa propre clé.
    donnees.update({"fiche": str(cible.uid), "saisie": str(uuid.uuid4()), "version": origine.version_id})
    return synchroniser(donnees, conflit.auteur, peut_saisir=lambda _: True, validee=True).fiche


def prochain_numero(gabarit: Gabarit) -> int:
    return (gabarit.versions.aggregate(m=Max("numero"))["m"] or 0) + 1
