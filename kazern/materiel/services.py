"""Règles métier du parc et de l'inventaire (spec 7.3, 9).

- La disponibilité technique d'un engin est historisée ; tout changement est journalisé.
- Le stock n'est jamais saisi : c'est la somme des mouvements, par lot de péremption.
- Une sortie qui rendrait un stock négatif est enregistrée mais ouvre une anomalie (spec 21.6).
- Les anomalies suivent le cycle ouverte → transmise → en cours → résolue → clôturée.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import utilisateurs_du_cis
from kazern.notifications.services import notifier
from kazern.organisation.valeurs_par_defaut import defaut

from .models import (
    Anomalie,
    Article,
    DotationEngin,
    DotationType,
    Emplacement,
    Engin,
    HistoriqueDisponibilite,
    Mouvement,
    SeuilStock,
    StatutEngin,
    SuiviAnomalie,
)

PALIERS_PEREMPTION = defaut("materiel.paliers_peremption")
PALIERS_ECHEANCE = defaut("materiel.paliers_echeance")
ENTRANTS = {Mouvement.Nature.ENTREE}
SORTANTS = {Mouvement.Nature.SORTIE, Mouvement.Nature.CONSOMMATION, Mouvement.Nature.PERTE, Mouvement.Nature.REFORME}


def referents(cis) -> list:
    return utilisateurs_du_cis(cis, [Role.REFERENT_MATERIEL])


def chefs_de_garde(cis) -> list:
    return utilisateurs_du_cis(cis, [Role.CHEF_GARDE])


# --- Disponibilité technique (spec 7.3, 9.1) ---------------------------------------------------


@transaction.atomic
def changer_disponibilite(
    engin: Engin, statut: str, *, motif: str = "", retour_prevu: date | None = None, par=None, systel_confirme=False
) -> HistoriqueDisponibilite:
    if statut not in StatutEngin.values:
        raise ValidationError("Statut inconnu.")
    if statut in (StatutEngin.INDISPONIBLE, StatutEngin.MAINTENANCE) and not motif.strip():
        raise ValidationError("Indiquez le motif de l'indisponibilité.")
    engin = Engin.objects.select_for_update().get(pk=engin.pk)
    avant = {"statut": engin.statut, "motif": engin.motif_indisponibilite}
    maintenant = timezone.now()
    HistoriqueDisponibilite.objects.filter(engin=engin, fin__isnull=True).update(fin=maintenant)
    entree = HistoriqueDisponibilite.objects.create(
        engin=engin,
        statut=statut,
        motif=motif.strip() if statut != StatutEngin.EN_SERVICE else "",
        retour_prevu=retour_prevu if statut != StatutEngin.EN_SERVICE else None,
        debut=maintenant,
        declare_par=par,
        systel_confirme=systel_confirme,
    )
    engin.statut = statut
    engin.motif_indisponibilite = entree.motif
    engin.retour_prevu = entree.retour_prevu
    engin.indisponibilite_proposee = ""
    engin.save(update_fields=["statut", "motif_indisponibilite", "retour_prevu", "indisponibilite_proposee"])
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=par,
        objet=engin,
        avant=avant,
        apres={"statut": statut, "motif": entree.motif, "systel": systel_confirme},
    )
    return entree


def proposer_indisponibilite(engin: Engin, motif: str, *, lien: str = "") -> None:
    """Élément critique non conforme : on propose, le chef de garde décide et reporte dans Systel."""
    Engin.objects.filter(pk=engin.pk).update(indisponibilite_proposee=motif[:200])
    engin.indisponibilite_proposee = motif[:200]
    notifier(
        chefs_de_garde(engin.cis),
        f"{engin.indicatif} : indisponibilité proposée",
        f"{motif}. Décidez de la disponibilité de l'engin et, si besoin, déclarez-la dans Systel.",
        categorie="materiel",
        lien=lien or reverse("materiel:engin", args=[engin.pk]),
        critique=True,
        cle_unicite=f"indispo:{engin.pk}:{lien or motif[:60]}",
        sms=f"{engin.indicatif} : indisponibilité proposée ({motif[:80]}).",
        cis=engin.cis,
    )


# --- Dotations (spec 9.2) ------------------------------------------------------------------


@dataclass
class LigneDotation:
    article: Article
    quantite: int
    emplacement: str
    specifique: bool = False


def dotation(engin: Engin) -> list[LigneDotation]:
    """Dotation théorique du type, surchargée par engin (quantité 0 = retirée de cet engin)."""
    lignes: dict[tuple[int, str], LigneDotation] = {}
    for d in DotationType.objects.filter(type_engin_id=engin.type_id).select_related("article"):
        lignes[(d.article_id, d.emplacement)] = LigneDotation(d.article, d.quantite, d.emplacement)
    for d in DotationEngin.objects.filter(engin=engin).select_related("article"):
        lignes[(d.article_id, d.emplacement)] = LigneDotation(d.article, d.quantite, d.emplacement, True)
    return sorted(
        (ligne for ligne in lignes.values() if ligne.quantite > 0),
        key=lambda ligne: (ligne.emplacement, ligne.article.libelle),
    )


# --- Stocks et mouvements (spec 9.3, 21.6) -----------------------------------------------------


def stock_par_lot(*, emplacements=None, articles=None) -> dict[tuple[int, int, date | None], int]:
    """(article, emplacement, péremption) → quantité. Somme des entrées moins somme des sorties."""
    filtres_dest, filtres_src = {}, {}
    if emplacements is not None:
        filtres_dest["destination__in"] = emplacements
        filtres_src["source__in"] = emplacements
    if articles is not None:
        filtres_dest["article__in"] = filtres_src["article__in"] = articles
    lots: dict[tuple, int] = defaultdict(int)
    for ligne in (
        Mouvement.objects.filter(destination__isnull=False, **filtres_dest)
        .values("article_id", "destination_id", "peremption")
        .annotate(q=Sum("quantite"))
    ):
        lots[(ligne["article_id"], ligne["destination_id"], ligne["peremption"])] += ligne["q"]
    for ligne in (
        Mouvement.objects.filter(source__isnull=False, **filtres_src)
        .values("article_id", "source_id", "peremption")
        .annotate(q=Sum("quantite"))
    ):
        lots[(ligne["article_id"], ligne["source_id"], ligne["peremption"])] -= ligne["q"]
    return dict(lots)


def stock(article, emplacement) -> int:
    return sum(stock_par_lot(emplacements=[emplacement], articles=[article]).values())


@dataclass
class LigneStock:
    emplacement: Emplacement
    article: Article
    quantite: int
    minimum: int | None
    peremption: date | None
    lots: list

    @property
    def sous_seuil(self) -> bool:
        return self.minimum is not None and self.quantite < self.minimum

    @property
    def jours_restants(self) -> int | None:
        return (self.peremption - timezone.localdate()).days if self.peremption else None


def etat_des_stocks(emplacements) -> list[LigneStock]:
    emplacements = list(emplacements)
    par_id = {e.pk: e for e in emplacements}
    lots = stock_par_lot(emplacements=emplacements)
    seuils = {
        (s.article_id, s.emplacement_id): s.minimum for s in SeuilStock.objects.filter(emplacement__in=emplacements)
    }
    regroupe: dict[tuple[int, int], list] = defaultdict(list)
    for (article_id, emplacement_id, peremption), quantite in lots.items():
        if quantite != 0:
            regroupe[(article_id, emplacement_id)].append((peremption, quantite))
    for cle in seuils:
        regroupe.setdefault(cle, [])
    articles = Article.objects.in_bulk({a for a, _ in regroupe})
    lignes = []
    for (article_id, emplacement_id), lots_ligne in regroupe.items():
        lots_ligne.sort(key=lambda lot: (lot[0] is None, lot[0] or date.max))
        positifs = [p for p, q in lots_ligne if q > 0 and p]
        lignes.append(
            LigneStock(
                emplacement=par_id[emplacement_id],
                article=articles[article_id],
                quantite=sum(q for _, q in lots_ligne),
                minimum=seuils.get((article_id, emplacement_id)),
                peremption=min(positifs) if positifs else None,
                lots=lots_ligne,
            )
        )
    lignes.sort(key=lambda ligne: (ligne.emplacement.ordre, ligne.emplacement.libelle, ligne.article.libelle))
    return lignes


def _verifier_sens(nature: str, source, destination) -> None:
    if nature in ENTRANTS and (source is not None or destination is None):
        raise ValidationError("Une entrée a une destination et pas de source.")
    if nature in SORTANTS and (source is None or destination is not None):
        raise ValidationError("Une sortie a une source et pas de destination.")
    if nature == Mouvement.Nature.TRANSFERT and (source is None or destination is None or source == destination):
        raise ValidationError("Un transfert va d'un emplacement à un autre.")


@transaction.atomic
def enregistrer_mouvement(
    *,
    nature: str,
    article: Article,
    quantite: int,
    source: Emplacement | None = None,
    destination: Emplacement | None = None,
    peremption: date | None = None,
    commentaire: str = "",
    par=None,
    uid: uuid.UUID | None = None,
) -> list[Mouvement]:
    """Enregistre un mouvement. Rejouable : un `uid` déjà vu ne crée rien (spec 21.5).

    Une sortie d'article périssable sans lot précisé est prise dans les lots qui périment
    en premier. Si le stock ne suffit pas, le mouvement est enregistré et une anomalie ouverte.
    """
    if quantite <= 0:
        raise ValidationError("La quantité doit être positive.")
    _verifier_sens(nature, source, destination)
    uid = uid or uuid.uuid4()
    deja = list(Mouvement.objects.filter(uid=uid))
    if deja:
        return deja
    commun = dict(
        nature=nature, article=article, source=source, destination=destination, commentaire=commentaire, par=par
    )
    if source is None:
        return [Mouvement.objects.create(uid=uid, quantite=quantite, peremption=peremption, **commun)]

    Emplacement.objects.select_for_update().filter(
        pk=source.pk
    ).order_by().first()  # sérialise les sorties concurrentes
    lots = stock_par_lot(emplacements=[source], articles=[article])
    disponibles = sorted(
        ((p, q) for (_, _, p), q in lots.items() if q > 0 and (peremption is None or p == peremption)),
        key=lambda lot: (lot[0] is None, lot[0] or date.max),
    )
    if peremption is not None or not article.perissable:
        disponibles = disponibles or [(peremption, 0)]
    reste, crees, rang = quantite, [], 0
    for lot, dispo in disponibles:
        prise = min(reste, dispo)
        if prise <= 0:
            continue
        crees.append(_creer(uid, rang, quantite=prise, peremption=lot, **commun))
        reste -= prise
        rang += 1
        if not reste:
            break
    if reste:
        lot = disponibles[-1][0] if disponibles else peremption
        crees.append(_creer(uid, rang, quantite=reste, peremption=lot, **commun))
        manque = stock(article, source)
        creer_anomalie(
            source.cis,
            f"Stock négatif : {article.libelle} ({source})",
            origine=Anomalie.Origine.STOCK,
            reference=f"mouvement:{uid}",
            article=article,
            engin=source.engin,
            priorite=Anomalie.Priorite.HAUTE,
            description=f"Sortie de {quantite} {article.unite} alors que le stock ne le permettait pas "
            f"(stock après mouvement : {manque}). Vérifiez l'inventaire.",
            par=par,
        )
    return crees


def _creer(uid, rang, **champs) -> Mouvement:
    return Mouvement.objects.create(uid=uid if rang == 0 else uuid.uuid5(uid, str(rang)), **champs)


def lots_a_surveiller(emplacements, jour: date | None = None, horizon: int = 60) -> list[dict]:
    """Lots en stock qui périment dans `horizon` jours (ou déjà périmés), le plus urgent d'abord."""
    jour = jour or timezone.localdate()
    emplacements = list(emplacements)
    par_id = {e.pk: e for e in emplacements}
    lots = [(cle, q) for cle, q in stock_par_lot(emplacements=emplacements).items() if q > 0 and cle[2]]
    articles = Article.objects.in_bulk({cle[0] for cle, _ in lots})
    resultat = []
    for (article_id, emplacement_id, peremption), quantite in lots:
        jours = (peremption - jour).days
        if jours <= horizon:
            resultat.append(
                {
                    "article": articles[article_id],
                    "emplacement": par_id[emplacement_id],
                    "peremption": peremption,
                    "quantite": quantite,
                    "jours": jours,
                    "palier": palier(jours, PALIERS_PEREMPTION),
                }
            )
    return sorted(resultat, key=lambda lot: (lot["peremption"], lot["article"].libelle))


def palier(jours: int, paliers) -> int | None:
    if jours < 0:
        return 0
    for seuil in sorted(paliers):
        if jours <= seuil:
            return seuil
    return None


def alerter_peremptions(jour: date | None = None) -> int:
    """Tâche quotidienne : une alerte par lot et par palier (60, 30, 7 jours, puis périmé)."""
    from kazern.organisation.models import CIS

    jour = jour or timezone.localdate()
    envoyees = 0
    for cis in CIS.objects.select_related("groupement"):
        lots = lots_a_surveiller(Emplacement.objects.filter(cis=cis), jour)
        destinataires = referents(cis)
        for lot in lots:
            if lot["palier"] is None:
                continue
            quand = "est périmé" if lot["jours"] < 0 else f"périme dans {lot['jours']} jour(s)"
            envoyees += len(
                notifier(
                    destinataires,
                    f"Péremption : {lot['article'].libelle}",
                    f"{lot['quantite']} {lot['article'].unite} en {lot['emplacement']} {quand} "
                    f"(le {lot['peremption']:%d/%m/%Y}).",
                    categorie="materiel",
                    lien=reverse("materiel:peremptions") + f"?cis={cis.pk}",
                    critique=lot["jours"] < 0,
                    cle_unicite=f"peremption:{lot['article'].pk}:{lot['emplacement'].pk}:{lot['peremption']}:"
                    f"{lot['palier']}",
                    push=lot["palier"] <= 7,
                    cis=cis,
                )
            )
    return envoyees


def alerter_echeances(jour: date | None = None) -> int:
    """Tâche quotidienne : échéances d'engins et contrôles de matériel sérialisé à 30 et 7 jours."""
    from .models import EcheanceEngin, MaterielSerialise

    jour = jour or timezone.localdate()
    limite = jour.toordinal() + max(PALIERS_ECHEANCE)
    envoyees = 0
    echeances = EcheanceEngin.objects.filter(date__lte=date.fromordinal(limite)).select_related(
        "engin__cis__groupement"
    )
    for e in echeances:
        jours = (e.date - jour).days
        p = palier(jours, PALIERS_ECHEANCE)
        envoyees += len(
            notifier(
                referents(e.engin.cis),
                f"{e.engin.indicatif} : {e.libelle}",
                f"Échéance {'dépassée' if jours < 0 else f'dans {jours} jour(s)'} (le {e.date:%d/%m/%Y}).",
                categorie="materiel",
                lien=reverse("materiel:engin", args=[e.engin_id]),
                cle_unicite=f"echeance-engin:{e.pk}:{e.date}:{p}",
                push=False,
                cis=e.engin.cis,
            )
        )
    materiels = MaterielSerialise.objects.filter(
        prochain_controle__lte=date.fromordinal(limite), statut=MaterielSerialise.Statut.EN_SERVICE
    ).select_related("article", "cis__groupement")
    for m in materiels:
        jours = (m.prochain_controle - jour).days
        p = palier(jours, PALIERS_ECHEANCE)
        envoyees += len(
            notifier(
                referents(m.cis),
                f"Contrôle : {m}",
                f"Contrôle {'dépassé' if jours < 0 else f'dans {jours} jour(s)'} (le {m.prochain_controle:%d/%m/%Y}).",
                categorie="materiel",
                lien=reverse("materiel:serialises") + f"?cis={m.cis_id}",
                cle_unicite=f"controle:{m.pk}:{m.prochain_controle}:{p}",
                push=False,
                cis=m.cis,
            )
        )
    return envoyees


# --- Anomalies (spec 9.4, 21.10) -----------------------------------------------------------


def creer_anomalie(
    cis,
    titre: str,
    *,
    origine: str = Anomalie.Origine.SAISIE,
    reference: str = "",
    priorite: str = Anomalie.Priorite.NORMALE,
    description: str = "",
    engin=None,
    materiel=None,
    article=None,
    par=None,
) -> Anomalie:
    """Crée une anomalie et prévient le référent matériel. Une même `reference` ne crée qu'une anomalie."""
    if reference:
        existante = Anomalie.objects.filter(origine=origine, reference_origine=reference).first()
        if existante:
            return existante
    try:
        with transaction.atomic():
            anomalie = Anomalie.objects.create(
                cis=cis,
                titre=titre[:150],
                origine=origine,
                reference_origine=reference,
                priorite=priorite,
                description=description,
                engin=engin,
                materiel=materiel,
                article=article,
                cree_par=par,
            )
    except IntegrityError:
        return Anomalie.objects.get(origine=origine, reference_origine=reference)
    critique = priorite == Anomalie.Priorite.CRITIQUE
    notifier(
        referents(cis),
        f"Anomalie{' critique' if critique else ''} : {anomalie.titre}",
        description or anomalie.titre,
        categorie="materiel",
        lien=reverse("materiel:anomalie", args=[anomalie.pk]),
        critique=critique,
        cle_unicite=f"anomalie:{anomalie.pk}",
        push=priorite in (Anomalie.Priorite.HAUTE, Anomalie.Priorite.CRITIQUE),
        cis=cis,
    )
    return anomalie


@transaction.atomic
def changer_statut(anomalie: Anomalie, vers: str, *, par=None, commentaire: str = "", destinataire: str = ""):
    anomalie = Anomalie.objects.select_for_update().get(pk=anomalie.pk)
    de = anomalie.statut
    if vers not in Anomalie.TRANSITIONS.get(de, set()):
        raise ValidationError("Ce changement d'état n'est pas possible.")
    commentaire = commentaire.strip()
    if vers == Anomalie.Statut.TRANSMISE:
        destinataire = destinataire.strip() or anomalie.destinataire
        if not destinataire:
            raise ValidationError("Indiquez l'atelier ou le service destinataire.")
        anomalie.destinataire = destinataire[:100]
    if vers == Anomalie.Statut.CLOTUREE:
        if not commentaire:
            raise ValidationError("La clôture doit être commentée.")
        anomalie.commentaire_cloture = commentaire
    if de == Anomalie.Statut.RESOLUE and vers == Anomalie.Statut.OUVERTE and not commentaire:
        raise ValidationError("Expliquez pourquoi le contrôle est négatif.")
    anomalie.statut = vers
    anomalie.save(update_fields=["statut", "destinataire", "commentaire_cloture", "modifie_le"])
    SuiviAnomalie.objects.create(anomalie=anomalie, de=de, vers=vers, commentaire=commentaire[:300], par=par)
    journaliser(
        EvenementAudit.Action.MODIFICATION, acteur=par, objet=anomalie, avant={"statut": de}, apres={"statut": vers}
    )
    if vers == Anomalie.Statut.RESOLUE:
        notifier(
            referents(anomalie.cis),
            f"Anomalie résolue : {anomalie.titre}",
            "Contrôlez la réparation puis clôturez, ou rouvrez si le contrôle est négatif.",
            categorie="materiel",
            lien=reverse("materiel:anomalie", args=[anomalie.pk]),
            cle_unicite=f"anomalie-resolue:{anomalie.pk}:{SuiviAnomalie.objects.filter(anomalie=anomalie).count()}",
            push=False,
            cis=anomalie.cis,
        )
    return anomalie
