"""Habillement : dotation type, état de chaque sapeur, demandes de tenue, stock par taille.

Le stock ne descend jamais sous zéro (contrainte en base et contrôle ici) ; chaque entrée ou sortie
laisse un mouvement, chaque étape d'une demande une trace datée, et tout passe au journal d'audit.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser

from .models import (
    DemandeTenue,
    DetentionTenue,
    DotationTenue,
    EtapeDemande,
    MouvementTenue,
    StockTenue,
    TaillesAgent,
    TypeTaille,
)

Action = EvenementAudit.Action
Etat = DemandeTenue.Etat
TRANSITIONS = {
    Etat.DEMANDEE: (Etat.COMMANDEE, Etat.DISPONIBLE, Etat.ANNULEE),
    Etat.COMMANDEE: (Etat.DISPONIBLE, Etat.ANNULEE),
    Etat.DISPONIBLE: (Etat.DISTRIBUEE, Etat.ANNULEE),
    Etat.DISTRIBUEE: (Etat.RECUPEREE,),
}
EN_ATTENTE = (Etat.DEMANDEE, Etat.COMMANDEE, Etat.DISPONIBLE)
LIBELLES_ACTIONS = {
    Etat.COMMANDEE: "Commandée",
    Etat.DISPONIBLE: "Arrivée, disponible",
    Etat.DISTRIBUEE: "Distribuée à l'agent",
    Etat.RECUPEREE: "Ancienne pièce récupérée",
    Etat.ANNULEE: "Annuler la demande",
}


# --- Dotation et état du sapeur -------------------------------------------------------------------


def _precision(dotation: DotationTenue) -> int:
    return 2 if dotation.grade_id else 1 if dotation.statut else 0


def dotation_requise(agent, dotations) -> dict:
    """Article → quantité attendue pour cet agent. La règle la plus précise l'emporte."""
    retenues: dict = {}
    for dotation in dotations:
        if dotation.statut and dotation.statut != agent.statut:
            continue
        if dotation.grade_id and dotation.grade_id != agent.grade_id:
            continue
        actuelle = retenues.get(dotation.article_id)
        if actuelle is None or _precision(dotation) > _precision(actuelle):
            retenues[dotation.article_id] = dotation
    return {d.article: d.quantite for d in retenues.values()}


@dataclass
class EtatTenue:
    agent: object
    manques: list = field(default_factory=list)  # (article, quantité manquante, taille à prévoir)
    tailles_manquantes: list = field(default_factory=list)
    detenu: dict = field(default_factory=dict)

    @property
    def complet(self) -> bool:
        return not self.manques

    @property
    def nombre_manquant(self) -> int:
        return sum(q for _, q, _ in self.manques)


def etats(agents, sdis) -> list[EtatTenue]:
    agents = list(agents)
    dotations = list(DotationTenue.objects.filter(sdis=sdis, actif=True, article__actif=True).select_related("article"))
    detenu = defaultdict(lambda: defaultdict(int))
    for d in DetentionTenue.objects.filter(agent__in=agents, quantite__gt=0):
        detenu[d.agent_id][d.article_id] += d.quantite
    tailles = {t.agent_id: t for t in TaillesAgent.objects.filter(agent__in=agents)}
    resultat = []
    for agent in agents:
        etat = EtatTenue(agent=agent, detenu=dict(detenu[agent.id]))
        mesures = tailles.get(agent.id) or TaillesAgent(agent=agent)
        for article, quantite in sorted(dotation_requise(agent, dotations).items(), key=lambda x: x[0].libelle):
            manque = quantite - detenu[agent.id][article.id]
            taille = mesures.taille_pour(article.type_taille)
            if manque > 0:
                etat.manques.append((article, manque, taille))
            if article.type_taille != TypeTaille.UNIQUE and not taille:
                libelle = TypeTaille(article.type_taille).label
                if libelle not in etat.tailles_manquantes:
                    etat.tailles_manquantes.append(libelle)
        resultat.append(etat)
    return sorted(resultat, key=lambda e: (e.complet, -e.nombre_manquant, e.agent.nom))


def enregistrer_tailles(tailles: TaillesAgent, par) -> TaillesAgent:
    champs = ("veste", "pantalon", "chaussures", "haut", "tete", "gants")
    ancien = TaillesAgent.objects.filter(pk=tailles.pk).first() if tailles.pk else None
    avant = {c: getattr(ancien, c) for c in champs} if ancien else None
    for champ in champs:
        setattr(tailles, champ, (getattr(tailles, champ) or "").strip().upper())
    tailles.save()
    journaliser(
        Action.MODIFICATION if avant else Action.CREATION,
        acteur=par,
        objet=tailles.agent,
        avant={"tailles": avant} if avant else None,
        apres={"tailles": {c: getattr(tailles, c) for c in champs}},
    )
    return tailles


# --- Stock ----------------------------------------------------------------------------------------


def mouvement(cis, article, taille: str, quantite: int, nature: str, par, *, agent=None, demande=None, commentaire=""):
    """Entrée (quantité positive) ou sortie (négative). Refusé si le stock passerait sous zéro."""
    if quantite == 0:
        raise ValidationError("La quantité ne peut pas être nulle.")
    taille = (taille or "").strip().upper()
    with transaction.atomic():
        stock, _ = StockTenue.objects.get_or_create(cis=cis, article=article, taille=taille)
        stock = StockTenue.objects.select_for_update().get(pk=stock.pk)
        if stock.quantite + quantite < 0:
            raise ValidationError(
                f"Stock insuffisant : {stock.quantite} {article.libelle} en taille {taille or 'unique'}."
            )
        stock.quantite += quantite
        stock.save(update_fields=["quantite"])
        trace = MouvementTenue.objects.create(
            cis=cis,
            article=article,
            taille=taille,
            nature=nature,
            quantite=quantite,
            agent=agent,
            demande=demande,
            commentaire=commentaire,
            par=par,
        )
        journaliser(
            Action.CREATION,
            acteur=par,
            objet=trace,
            apres={"article": article.code, "taille": taille, "quantite": quantite, "stock": stock.quantite},
        )
    return trace


def _detention(agent, article, taille: str, delta: int) -> None:
    detention, _ = DetentionTenue.objects.get_or_create(agent=agent, article=article, taille=taille)
    detention.quantite = max(0, detention.quantite + delta)
    detention.save(update_fields=["quantite"])


# --- Demandes -------------------------------------------------------------------------------------


def demander(demande: DemandeTenue, par) -> DemandeTenue:
    from kazern.comptes.perimetre import utilisateurs_du_cis
    from kazern.notifications.services import notifier

    from .droits import ROLES_RH

    demande.taille = (demande.taille or "").strip().upper()
    if demande.article.type_taille != TypeTaille.UNIQUE and not demande.taille:
        raise ValidationError("Précisez la taille.")
    demande.cree_par = par
    demande.etat = Etat.DEMANDEE
    demande.full_clean()
    with transaction.atomic():
        demande.save()
        EtapeDemande.objects.create(demande=demande, etat=Etat.DEMANDEE, par=par, commentaire=demande.precision)
        journaliser(Action.CREATION, acteur=par, objet=demande, apres=_instantane(demande))
    notifier(
        [u for u in utilisateurs_du_cis(demande.cis, ROLES_RH) if u.pk != par.pk],
        "Demande de tenue",
        f"{demande.agent} : {demande.quantite} × {demande.article} {demande.taille}".strip(),
        categorie="habillement",
        lien=reverse("rh:demande", args=[demande.uid]),
        cis=demande.cis,
        email=False,
    )
    return demande


def _instantane(demande: DemandeTenue) -> dict:
    return {
        "agent": demande.agent_id,
        "article": demande.article.code,
        "taille": demande.taille,
        "quantite": demande.quantite,
        "etat": demande.etat,
    }


def avancer(demande: DemandeTenue, cible: str, par, *, commentaire="", taille_rendue="", remise_en_stock=False):
    """Passe la demande à l'étape suivante et en tire les conséquences sur le stock et la dotation."""
    from kazern.notifications.services import notifier

    with transaction.atomic():
        demande = DemandeTenue.objects.select_for_update().select_related("article", "agent", "cis").get(pk=demande.pk)
        if cible not in TRANSITIONS.get(demande.etat, ()):
            raise ValidationError(
                f"Une demande « {demande.get_etat_display().lower()} » ne peut pas passer à « {Etat(cible).label.lower()} »."
            )
        avant = _instantane(demande)
        precedent = demande.etat
        if cible == Etat.DISPONIBLE:
            if precedent == Etat.COMMANDEE:
                mouvement(
                    demande.cis,
                    demande.article,
                    demande.taille,
                    demande.quantite,
                    MouvementTenue.Nature.ENTREE,
                    par,
                    demande=demande,
                    commentaire="Livraison de la commande",
                )
            else:
                stock = StockTenue.objects.filter(
                    cis=demande.cis, article=demande.article, taille=demande.taille
                ).first()
                if stock is None or stock.quantite < demande.quantite:
                    raise ValidationError("Pas assez de pièces en stock : passez la demande en « commandée ».")
        elif cible == Etat.DISTRIBUEE:
            mouvement(
                demande.cis,
                demande.article,
                demande.taille,
                -demande.quantite,
                MouvementTenue.Nature.SORTIE,
                par,
                agent=demande.agent,
                demande=demande,
                commentaire="Distribution",
            )
            _detention(demande.agent, demande.article, demande.taille, demande.quantite)
        elif cible == Etat.RECUPEREE:
            taille_rendue = (taille_rendue or "").strip().upper()
            _detention(demande.agent, demande.article, taille_rendue, -demande.quantite)
            if remise_en_stock:
                mouvement(
                    demande.cis,
                    demande.article,
                    taille_rendue,
                    demande.quantite,
                    MouvementTenue.Nature.RETOUR,
                    par,
                    agent=demande.agent,
                    demande=demande,
                    commentaire="Ancienne pièce remise en stock",
                )
            commentaire = " ".join(
                x
                for x in (
                    commentaire,
                    f"Taille rendue : {taille_rendue or 'unique'}.",
                    "Remise en stock." if remise_en_stock else "Non remise en stock.",
                )
                if x
            )
        demande.etat = cible
        demande.save(update_fields=["etat", "modifie_le"])
        EtapeDemande.objects.create(demande=demande, etat=cible, par=par, commentaire=commentaire[:250])
        journaliser(Action.MODIFICATION, acteur=par, objet=demande, avant=avant, apres=_instantane(demande))
    if cible == Etat.DISPONIBLE and demande.agent.utilisateur_id:
        notifier(
            [demande.agent.utilisateur],
            "Votre tenue est disponible",
            f"{demande.quantite} × {demande.article} {demande.taille} : à retirer auprès du gestionnaire.".strip(),
            categorie="habillement",
            lien=reverse("rh:mes_tenues"),
            cis=demande.cis,
        )
    return demande


def actions_possibles(demande: DemandeTenue) -> list[tuple[str, str]]:
    return [(e, LIBELLES_ACTIONS[e]) for e in TRANSITIONS.get(demande.etat, ())]
