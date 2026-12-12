"""Confirmation de présence avant la garde (spec 5, 21.5, 21.10, 21.11).

- Demande à J-X (X paramétrable par CIS et par régime, borné de J-5 à J-1 : la confirmation est une
  affaire de jours, pas de semaines), relance à J-1, puis à H-Y.
- Le chef de garde peut demander une confirmation sans attendre J-X (unitaire ou toute une garde).
- À H-Y sans réponse : « non confirmée », en alerte, chef de garde notifié.
- Refus : poste libéré, chef de garde et chef de centre notifiés avec les remplaçants classés.
- Liens signés : jeton HMAC (confirmation, action, nonce, expiration), expiration au début de la
  garde, nonce consommé en base, aucune donnée exposée, une seule action autorisée.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Habilitation, Role
from kazern.notifications.models import Notification
from kazern.notifications.services import notifier
from kazern.organisation.selectors import valeur_parametre
from kazern.organisation.valeurs_par_defaut import defaut

from . import selectors
from .models import AffectationGarde, Confirmation, JetonConfirmation, Planning

DELAI_JOURS_DEFAUT = defaut("confirmation.delai_jours")
DELAI_JOURS_MIN, DELAI_JOURS_MAX = 1, 5
RELANCE_HEURES_DEFAUT = defaut("confirmation.relance_heures")
ACTIONS = ("oui", "non")


def delai_jours(cis, regime, jour) -> int:
    general = valeur_parametre("confirmation.delai_jours", cis, jour, defaut=DELAI_JOURS_DEFAUT)
    valeur = int(valeur_parametre(f"confirmation.delai_jours.{regime}", cis, jour, defaut=general))
    return min(max(valeur, DELAI_JOURS_MIN), DELAI_JOURS_MAX)


def relance_heures(cis, jour) -> float:
    return float(valeur_parametre("confirmation.relance_heures", cis, jour, defaut=RELANCE_HEURES_DEFAUT))


# --- Liens signés -------------------------------------------------------------------------------


def _secret() -> bytes:
    base = settings.KAZERN_SECRET_LIENS or settings.SECRET_KEY
    return hashlib.sha256(f"kazern-liens:{base}".encode()).digest()


def _b64(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).rstrip(b"=").decode()


def creer_jeton(confirmation: Confirmation, action: str) -> str:
    nonce = secrets.token_hex(16)
    expire = confirmation.debut
    JetonConfirmation.objects.create(confirmation=confirmation, action=action, nonce=nonce, expire_le=expire)
    charge = f"{confirmation.pk}.{action}.{nonce}.{int(expire.timestamp())}"
    signature = hmac.new(_secret(), charge.encode(), hashlib.sha256).digest()
    return f"{_b64(charge.encode())}.{_b64(signature)}"


@dataclass(frozen=True)
class LienValide:
    confirmation: Confirmation
    action: str
    jeton: JetonConfirmation


def verifier_jeton(jeton: str, maintenant: datetime | None = None) -> LienValide | None:
    """Renvoie le lien s'il est intègre, non expiré et non consommé ; sinon None (page neutre)."""
    maintenant = maintenant or timezone.now()
    try:
        charge_b64, signature_b64 = jeton.split(".")
        charge = base64.urlsafe_b64decode(charge_b64 + "=" * (-len(charge_b64) % 4)).decode()
        signature = base64.urlsafe_b64decode(signature_b64 + "=" * (-len(signature_b64) % 4))
        confirmation_id, action, nonce, expire = charge.split(".")
    except (ValueError, UnicodeDecodeError):
        return None
    attendu = hmac.new(_secret(), charge.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(attendu, signature) or action not in ACTIONS:
        return None
    if int(expire) <= maintenant.timestamp():
        return None
    ligne = (
        JetonConfirmation.objects.select_related("confirmation__agent", "confirmation__creneau__planning__cis")
        .filter(nonce=nonce, confirmation_id=confirmation_id, action=action, consomme_le__isnull=True)
        .first()
    )
    if ligne is None or ligne.expire_le <= maintenant:
        return None
    return LienValide(ligne.confirmation, action, ligne)


@transaction.atomic
def utiliser_lien(jeton: str, motif: str = "") -> Confirmation | None:
    lien = verifier_jeton(jeton)
    if lien is None:
        return None
    # Une réponse consomme tous les liens envoyés pour cette confirmation.
    consommes = JetonConfirmation.objects.filter(
        confirmation=lien.confirmation, consomme_le__isnull=True, pk=lien.jeton.pk
    ).update(consomme_le=timezone.now())
    if not consommes:
        return None  # course : déjà utilisé
    JetonConfirmation.objects.filter(confirmation=lien.confirmation, consomme_le__isnull=True).update(
        consomme_le=timezone.now()
    )
    return repondre(lien.confirmation, lien.action == "oui", motif, canal="lien")


# --- Demandes et relances ---------------------------------------------------------------------


def _url(chemin: str) -> str:
    return settings.KAZERN_URL_PUBLIQUE.rstrip("/") + chemin


def _libelle(confirmation: Confirmation) -> str:
    local = timezone.localtime(confirmation.debut)
    return f"{confirmation.creneau.modele.libelle} du {local:%d/%m à %H:%M}"


def _envoyer(confirmation: Confirmation, nature: str) -> None:
    utilisateur = confirmation.agent.utilisateur
    if utilisateur is None:
        return
    oui = creer_jeton(confirmation, "oui")
    creer_jeton(confirmation, "non")
    titres = {
        "demande": "Confirmez votre garde",
        "veille": "Rappel : confirmez votre garde de demain",
        "finale": "Dernier rappel : garde non confirmée",
    }
    libelle = _libelle(confirmation)
    notifier(
        [utilisateur],
        titres[nature],
        f"{libelle} au {confirmation.creneau.planning.cis.nom}. Confirmez ou indiquez que vous ne pourrez pas venir.",
        categorie="confirmation",
        lien=reverse("planning:confirmation", args=[confirmation.pk]),
        cle_unicite=f"confirmation:{confirmation.pk}:{nature}",
        critique=nature == "finale",
        sms=f"Garde {timezone.localtime(confirmation.debut):%d/%m %H:%M}. Confirmer : {_url(reverse('confirmer_lien', args=[oui]))}",
        cis=confirmation.creneau.planning.cis,
    )


def _chefs(cis) -> list:
    habilitations = Habilitation.objects.filter(role__in=[Role.CHEF_GARDE, Role.CHEF_CENTRE], cis=cis).select_related(
        "utilisateur"
    )
    return list({h.utilisateur for h in habilitations})


def traiter_confirmations(maintenant: datetime | None = None) -> dict:
    """Tâche planifiée : crée les demandes à J-X, relance à J-1 et à H-Y, passe en alerte à H-Y."""
    maintenant = maintenant or timezone.now()
    bilan = {"demandes": 0, "relances": 0, "non_confirmees": 0}
    a_venir = (
        AffectationGarde.objects.filter(
            creneau__planning__etat=Planning.Etat.PUBLIE,
            debut__gt=maintenant,
            debut__lte=maintenant + timedelta(days=15),
        )
        .annotate(
            deja=Exists(Confirmation.objects.filter(creneau_id=OuterRef("creneau_id"), agent_id=OuterRef("agent_id")))
        )
        .filter(deja=False)
        .select_related("creneau__planning__cis", "creneau__modele", "agent__utilisateur")
    )
    for affectation in a_venir:
        cis = affectation.creneau.planning.cis
        if affectation.debut - timedelta(days=delai_jours(cis, affectation.regime, maintenant.date())) > maintenant:
            continue
        confirmation, cree = Confirmation.objects.get_or_create(
            creneau=affectation.creneau,
            agent=affectation.agent,
            defaults={
                "affectation": affectation,
                "engin": affectation.engin,
                "poste": affectation.poste,
                "debut": affectation.debut,
            },
        )
        if cree:
            _envoyer(confirmation, "demande")
            bilan["demandes"] += 1
    en_attente = Confirmation.objects.filter(
        etat=Confirmation.Etat.ATTENTE, debut__gt=maintenant, affectation__isnull=False
    ).select_related("creneau__planning__cis", "creneau__modele", "agent__utilisateur")
    for confirmation in en_attente:
        cis = confirmation.creneau.planning.cis
        limite = confirmation.debut - timedelta(hours=relance_heures(cis, maintenant.date()))
        if maintenant >= limite:
            confirmation.etat = Confirmation.Etat.NON_CONFIRMEE
            confirmation.relance_finale_le = maintenant
            confirmation.save(update_fields=["etat", "relance_finale_le"])
            _envoyer(confirmation, "finale")
            notifier(
                _chefs(cis),
                "Garde non confirmée",
                f"{confirmation.agent} n'a pas confirmé : {_libelle(confirmation)}"
                f"{' — ' + str(confirmation.engin) + ' ' + confirmation.poste.libelle if confirmation.poste else ''}.",
                categorie="confirmation",
                critique=True,
                lien=reverse("confirmations:suivi") + f"?cis={cis.pk}",
                cle_unicite=f"non-confirmee:{confirmation.pk}",
                cis=cis,
            )
            bilan["non_confirmees"] += 1
        elif confirmation.relance_veille_le is None and maintenant >= confirmation.debut - timedelta(days=1):
            confirmation.relance_veille_le = maintenant
            confirmation.save(update_fields=["relance_veille_le"])
            _envoyer(confirmation, "veille")
            bilan["relances"] += 1
    return bilan


def demander(affectation: AffectationGarde, par) -> Confirmation | None:
    """Demande de confirmation envoyée tout de suite par le chef de garde (sans attendre J-X).

    Rien si la garde a commencé ou si une confirmation existe déjà pour ce poste.
    """
    if affectation.debut <= timezone.now() or affectation.creneau.planning.etat != Planning.Etat.PUBLIE:
        return None
    with transaction.atomic():
        confirmation, cree = Confirmation.objects.get_or_create(
            creneau=affectation.creneau,
            agent=affectation.agent,
            defaults={
                "affectation": affectation,
                "engin": affectation.engin,
                "poste": affectation.poste,
                "debut": affectation.debut,
            },
        )
        if not cree:
            return None
        journaliser(EvenementAudit.Action.CREATION, acteur=par, objet=confirmation, apres={"demande": "manuelle"})
        transaction.on_commit(lambda: _envoyer(confirmation, "demande"))
    return confirmation


def demander_pour_la_garde(creneau, par) -> int:
    """Toutes les confirmations encore non demandées d'une garde, en une fois."""
    affectations = (
        AffectationGarde.objects.filter(creneau=creneau)
        .annotate(
            deja=Exists(Confirmation.objects.filter(creneau_id=OuterRef("creneau_id"), agent_id=OuterRef("agent_id")))
        )
        .filter(deja=False)
        .select_related("creneau__planning", "agent__utilisateur", "engin", "poste")
    )
    return sum(demander(a, par) is not None for a in affectations)


# --- Réponses ------------------------------------------------------------------------------------


def remplacants(creneau, engin, poste, limite: int = 5, exclure=None) -> list:
    """Remplaçants proposés (P3.3), classés sans alerte d'abord, puis les moins chargés.

    Seuls figurent les agents disponibles sur toute la garde (disponibilité déclarée ou équipe du jour),
    non affectés sur un créneau qui la chevauche et éligibles au poste (contrôles bloquants de `verifier_lot`).
    """
    from . import services

    if poste is None:
        return []
    agents = list(
        selectors.agents_du_cis_sur_periode(creneau.planning.cis_id, creneau.debut.date(), creneau.fin.date())
    )
    presents = selectors.presences([creneau]).par_creneau.get(creneau.id, set())
    agents = [a for a in agents if a.id in presents and a != exclure]
    verdicts = services.verifier_lot(creneau, poste, agents)
    situation = services.situation_du_planning(creneau.planning)
    possibles = [a for a in agents if not verdicts[a.id][1]]
    possibles.sort(key=lambda a: (bool(verdicts[a.id][2]), situation.heures_mois.get(a.id, 0), a.nom))
    return [(a, True, verdicts[a.id][2]) for a in possibles[:limite]]


@transaction.atomic
def repondre(confirmation: Confirmation, oui: bool, motif: str = "", canal: str = "application") -> Confirmation:
    from . import services

    confirmation = Confirmation.objects.select_for_update().get(pk=confirmation.pk)
    if confirmation.etat not in (Confirmation.Etat.ATTENTE, Confirmation.Etat.NON_CONFIRMEE):
        raise services.ErreurBloquante("cette garde n'attend plus de réponse")
    if confirmation.debut <= timezone.now():
        raise services.ErreurBloquante("la garde a commencé")
    if confirmation.affectation_id is None:
        raise services.ErreurBloquante("vous n'êtes plus affecté à cette garde")
    acteur = confirmation.agent.utilisateur
    confirmation.repondu_le = timezone.now()
    confirmation.canal_reponse = canal
    confirmation.motif = motif.strip()[:200]
    JetonConfirmation.objects.filter(confirmation=confirmation, consomme_le__isnull=True).update(
        consomme_le=timezone.now()
    )
    # Réponse reçue : les rappels en attente (dont le repli SMS) n'ont plus lieu d'être.
    Notification.objects.filter(cle_unicite__startswith=f"confirmation:{confirmation.pk}:", lue_le__isnull=True).update(
        lue_le=timezone.now()
    )
    if oui:
        confirmation.etat = Confirmation.Etat.CONFIRMEE
        confirmation.save(update_fields=["etat", "repondu_le", "canal_reponse", "motif"])
        journaliser(EvenementAudit.Action.MODIFICATION, acteur=acteur, objet=confirmation, apres={"etat": "confirmee"})
        return confirmation
    confirmation.etat = Confirmation.Etat.REFUSEE
    confirmation.save(update_fields=["etat", "repondu_le", "canal_reponse", "motif"])
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=acteur,
        objet=confirmation,
        apres={"etat": "refusee", "motif": confirmation.motif},
    )
    creneau, engin, poste = confirmation.creneau, confirmation.engin, confirmation.poste
    services.retirer(
        confirmation.affectation, acteur, f"refus de confirmation : {confirmation.motif}", notifier_agent=False
    )
    liste = remplacants(creneau, engin, poste, exclure=confirmation.agent)
    noms = ", ".join(str(a) for a, _, _ in liste) or "aucun agent disponible et qualifié"
    cis = creneau.planning.cis
    notifier(
        _chefs(cis),
        "Garde refusée : poste libéré",
        f"{confirmation.agent} ne pourra pas assurer {_libelle(confirmation)}"
        f"{' — ' + str(engin) + ' ' + poste.libelle if poste else ''}"
        f"{' (« ' + confirmation.motif + ' »)' if confirmation.motif else ''}. Remplaçants possibles : {noms}.",
        categorie="confirmation",
        critique=True,
        lien=reverse("planning:creneau", args=[creneau.pk]),
        cis=cis,
    )
    return confirmation


def marquer_remplacees(creneau, engin, poste, nouvel_agent) -> int:
    """Appelé à chaque affectation : un poste refusé ou non confirmé repourvu passe à « remplacée »."""
    return (
        Confirmation.objects.filter(
            creneau=creneau,
            engin=engin,
            poste=poste,
            etat__in=[Confirmation.Etat.REFUSEE, Confirmation.Etat.NON_CONFIRMEE],
        )
        .exclude(agent=nouvel_agent)
        .update(etat=Confirmation.Etat.REMPLACEE)
    )


# --- Suivi (spec 5.4) --------------------------------------------------------------------------


def suivi(cis, debut: datetime, fin: datetime) -> list[dict]:
    """Une ligne par poste tenu ou libéré sur la période, avec l'état de sa confirmation."""
    lignes = []
    confirmations = {
        (c.creneau_id, c.agent_id): c
        for c in Confirmation.objects.filter(creneau__planning__cis=cis, debut__gte=debut, debut__lt=fin)
    }
    affectations = (
        AffectationGarde.objects.filter(creneau__planning__cis=cis, debut__gte=debut, debut__lt=fin)
        .exclude(creneau__planning__etat=Planning.Etat.BROUILLON)
        .select_related("creneau__modele", "agent__grade", "engin", "poste")
        .order_by("debut", "engin__ordre", "poste__ordre")
    )
    vus = set()
    for a in affectations:
        c = confirmations.get((a.creneau_id, a.agent_id))
        if c:
            vus.add(c.pk)
        lignes.append({"affectation": a, "confirmation": c, "debut": a.debut, "creneau": a.creneau, "agent": a.agent})
    for c in confirmations.values():
        if c.pk not in vus and c.etat in (Confirmation.Etat.REFUSEE, Confirmation.Etat.NON_CONFIRMEE):
            lignes.append(
                {"affectation": None, "confirmation": c, "debut": c.debut, "creneau": c.creneau, "agent": c.agent}
            )
    lignes.sort(key=lambda x: (x["debut"], x["creneau"].pk))
    return lignes
