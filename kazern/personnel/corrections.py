"""Corriger, terminer ou annuler une absence, un titre ou un engagement (T104, RF-29, A35).

Chaque opération est motivée et journalisée avec l'état avant et après : l'état antérieur reste
consultable dans l'historique de la fiche, même après une annulation (la ligne est supprimée, son
instantané demeure dans le journal d'audit, en ajout seul). Le planning et les prévisions relisent
absences, titres et engagements à chaque calcul : aucun recalcul différé n'est nécessaire.

Droits (lecture retenue en attendant V02) : la gestion RH du périmètre pour tout ; l'agent pour ses
propres absences qu'il a lui-même saisies, jamais pour une absence posée par un autre rôle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser

from . import forms, selectors
from .models import Absence, Engagement, Titre


@dataclass(frozen=True)
class Nature:
    modele: type
    formulaire: type
    libelle: str
    champ_fin: str  # date ou instant de fin, pour « terminer »


NATURES = {
    "absence": Nature(Absence, forms.FormulaireAbsence, "absence", "fin"),
    "titre": Nature(Titre, forms.FormulaireTitre, "permis ou habilitation", "valide_jusqu_au"),
    "engagement": Nature(Engagement, forms.FormulaireEngagement, "engagement", "fin"),
}
ACTIONS = {"corriger": "Corriger", "terminer": "Terminer par anticipation", "annuler": "Annuler"}
TYPES_AUDIT = [n.modele._meta.label_lower for n in NATURES.values()]


def peut_corriger(utilisateur, objet) -> bool:
    agent = objet.agent
    if selectors.peut_gerer(utilisateur, agent):
        return True
    return (
        isinstance(objet, Absence) and agent.utilisateur_id == utilisateur.id and objet.saisie_par_id == utilisateur.id
    )


def instantane(objet) -> dict:
    """État lisible d'une ligne, pour le journal (valeurs en texte, clés étrangères en libellé)."""
    etat = {"agent": objet.agent_id, "nature": type(objet).__name__.lower(), "libelle": str(objet)}
    for champ in objet._meta.concrete_fields:
        if champ.name in ("id", "agent", "cree_le"):
            continue
        valeur = getattr(objet, champ.name)
        if isinstance(valeur, datetime):
            valeur = timezone.localtime(valeur).strftime("%d/%m/%Y %H:%M")
        elif isinstance(valeur, date):
            valeur = valeur.strftime("%d/%m/%Y")
        elif valeur is not None and not isinstance(valeur, int | float | str | bool):
            valeur = str(valeur)
        etat[champ.name] = valeur
    return etat


def _motif(motif: str) -> str:
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError("Indiquez le motif de la correction.")
    return motif


@transaction.atomic
def corriger(objet, acteur, formulaire, motif: str):
    """`formulaire` : formulaire lié à `objet` et valide."""
    motif = _motif(motif)
    avant = instantane(type(objet).objects.get(pk=objet.pk))
    objet = formulaire.save(commit=False)
    objet.full_clean()
    objet.save()
    _suivre_engagement(objet.agent, avant, objet)
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=acteur,
        objet=objet,
        avant=avant,
        apres={**instantane(objet), "operation": "correction", "motif": motif},
    )
    return objet


@transaction.atomic
def terminer(objet, acteur, fin, motif: str):
    """Fin anticipée : la nouvelle fin précède la fin prévue et suit le début."""
    motif = _motif(motif)
    nature = next(n for n in NATURES.values() if isinstance(objet, n.modele))
    actuelle = getattr(objet, nature.champ_fin)
    debut = getattr(objet, "debut", None) or getattr(objet, "obtenu_le", None)
    if debut is not None and fin <= debut:
        raise ValidationError("La nouvelle fin doit suivre le début.")
    if actuelle is not None and fin >= actuelle:
        raise ValidationError("Une fin anticipée doit précéder la fin prévue ; sinon, corrigez la ligne.")
    avant = instantane(objet)
    setattr(objet, nature.champ_fin, fin)
    objet.full_clean()
    objet.save(update_fields=[nature.champ_fin])
    _suivre_engagement(objet.agent, avant, objet)
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=acteur,
        objet=objet,
        avant=avant,
        apres={**instantane(objet), "operation": "fin anticipée", "motif": motif},
    )
    return objet


@transaction.atomic
def annuler(objet, acteur, motif: str) -> None:
    """Saisie erronée : la ligne disparaît des calculs, son instantané reste au journal."""
    motif = _motif(motif)
    avant = instantane(objet)
    agent = objet.agent
    journaliser(
        EvenementAudit.Action.SUPPRESSION,
        acteur=acteur,
        objet=objet,
        avant=avant,
        apres={"agent": agent.pk, "nature": avant["nature"], "operation": "annulation", "motif": motif},
    )
    objet.delete()
    _suivre_engagement(agent, avant, None)


def _suivre_engagement(agent, avant: dict, objet) -> None:
    """La date de sortie déduite d'un engagement suit sa correction (cf. `views.ajouter`)."""
    if avant.get("nature") != "engagement" or agent.date_sortie is None:
        return
    ancienne_fin = datetime.strptime(avant["fin"], "%d/%m/%Y").date()
    if agent.date_sortie != ancienne_fin:
        return  # date de sortie posée indépendamment : on n'y touche pas
    fins = list(agent.engagements.values_list("fin", flat=True))
    agent.date_sortie = max(fins) if fins else None
    agent.save(update_fields=["date_sortie"])


def historique(agent, limite: int = 30):
    """Corrections, fins anticipées et annulations des absences, titres et engagements de l'agent."""
    return list(
        EvenementAudit.objects.filter(
            objet_type__in=TYPES_AUDIT,
            action__in=[EvenementAudit.Action.MODIFICATION, EvenementAudit.Action.SUPPRESSION],
            apres__agent=agent.pk,
        )
        .select_related("acteur")
        .order_by("-horodatage")[:limite]
    )
