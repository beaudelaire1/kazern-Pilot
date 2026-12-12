"""Règles du registre, de la main courante et des rapports (spec 7.1, 7.4, 8).

- Saisie a posteriori pré-remplie depuis la feuille de garde du créneau ; n° Systel unique.
- Main courante en ajout seul ; une passation y laisse sa trace.
- Rapport : rédaction (chef d'agrès) → validation (chef de garde ou de centre) → verrouillage.
  Une correction crée une version suivante ; l'ancienne reste lisible, marquée remplacée.
- À la validation : le matériel consommé décrémente le stock (seulement l'écart avec la version
  précédente, donc jamais deux fois), le matériel endommagé ouvre une anomalie.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import utilisateurs_du_cis
from kazern.core.temps import instant_local
from kazern.materiel import services as materiel
from kazern.materiel.models import Anomalie, Engin, Mouvement, StatutEngin
from kazern.notifications.services import notifier
from kazern.organisation.selectors import valeur_parametre
from kazern.organisation.valeurs_par_defaut import defaut
from kazern.planning.models import AffectationGarde, Creneau, Planning

from .models import (
    EnginEngage,
    EvenementMainCourante,
    Intervention,
    MaterielRapport,
    Passation,
    PersonnelEngage,
    Rapport,
)

ESPACE_MOUVEMENTS = uuid.UUID("6f1c3a4e-8b7d-4f0a-9a51-2c3d4e5f6a7b")
DELAI_RAPPORT_HEURES = defaut("rapport.delai_heures")


# --- Pré-remplissage depuis la feuille de garde (spec 7.1) ------------------------------------


@dataclass
class PreRemplissage:
    creneau: Creneau | None
    engins: list = field(default_factory=list)
    personnel: list = field(default_factory=list)  # (affectation)


def pre_remplir(cis, instant: datetime) -> PreRemplissage:
    creneau = (
        Creneau.objects.filter(planning__cis=cis, planning__etat__in=[Planning.Etat.PUBLIE, Planning.Etat.VERROUILLE])
        .filter(debut__lte=instant, fin__gt=instant)
        .prefetch_related("engins")
        .first()
    )
    if creneau is None:
        return PreRemplissage(None, list(Engin.objects.filter(cis=cis, statut=StatutEngin.EN_SERVICE)))
    affectations = list(
        AffectationGarde.objects.filter(creneau=creneau)
        .select_related("agent__grade", "engin", "poste")
        .order_by("engin__ordre", "poste__ordre")
    )
    engins = list(creneau.engins.all()) or sorted({a.engin for a in affectations if a.engin}, key=lambda e: e.ordre)
    return PreRemplissage(creneau, engins, affectations)


# --- Enregistrement a posteriori ------------------------------------------------------------


@transaction.atomic
def enregistrer_intervention(cis, donnees: dict, *, engins, personnel, par) -> Intervention:
    """`personnel` : liste de (agent, engin | None, fonction, libellé du poste)."""
    intervention = Intervention(sdis_id=cis.groupement.sdis_id, cis=cis, cree_par=par, **donnees)
    intervention.clean()
    if Intervention.objects.filter(sdis_id=cis.groupement.sdis_id, numero_systel=intervention.numero_systel).exists():
        raise ValidationError({"numero_systel": "Ce numéro Systel est déjà enregistré."})
    intervention.creneau = pre_remplir(cis, intervention.alerte).creneau
    try:
        with transaction.atomic():
            intervention.save()
    except IntegrityError as exc:
        raise ValidationError({"numero_systel": "Ce numéro Systel est déjà enregistré."}) from exc
    for engin in engins:
        EnginEngage.objects.create(intervention=intervention, engin=engin)
        Rapport.objects.create(intervention=intervention, engin=engin)
    vus = set()
    for agent, engin, fonction, libelle in personnel:
        if agent.pk in vus:
            continue
        vus.add(agent.pk)
        PersonnelEngage.objects.create(
            intervention=intervention, agent=agent, engin=engin, fonction=fonction or "", libelle_poste=libelle or ""
        )
    if not engins:
        Rapport.objects.create(intervention=intervention)
    EvenementMainCourante.objects.create(
        cis=cis,
        horodatage=intervention.alerte,
        categorie=EvenementMainCourante.Categorie.INTERVENTION,
        texte=f"Intervention {intervention.numero_systel} — {intervention.get_nature_display()} à {intervention.commune}"
        f" ({', '.join(e.indicatif for e in engins) or 'sans engin'}).",
        auteur=par,
        intervention=intervention,
    )
    journaliser(
        EvenementAudit.Action.CREATION, acteur=par, objet=intervention, apres={"systel": intervention.numero_systel}
    )
    return intervention


# --- Main courante et passation (spec 7.4) ----------------------------------------------------


def ajouter_evenement(cis, categorie: str, texte: str, par, *, horodatage=None, rectifie=None) -> EvenementMainCourante:
    texte = texte.strip()
    if not texte:
        raise ValidationError("Décrivez l'événement.")
    if rectifie is not None and rectifie.cis_id != cis.pk:
        raise ValidationError("Événement d'un autre centre.")
    return EvenementMainCourante.objects.create(
        cis=cis,
        categorie=categorie,
        texte=texte,
        auteur=par,
        horodatage=min(horodatage or timezone.now(), timezone.now()),
        rectifie=rectifie,
    )


def etat_pour_passation(cis) -> dict:
    hors_service = list(
        Engin.objects.filter(cis=cis)
        .exclude(statut__in=[StatutEngin.EN_SERVICE, StatutEngin.REFORME])
        .order_by("ordre")
    )
    proposees = list(Engin.objects.filter(cis=cis).exclude(indisponibilite_proposee="").order_by("ordre"))
    return {
        "hors_service": hors_service,
        "proposees": proposees,
        "anomalies": Anomalie.objects.filter(cis=cis).exclude(statut=Anomalie.Statut.CLOTUREE).count(),
        "rapports_en_attente": Rapport.objects.filter(
            intervention__cis=cis, statut__in=[Rapport.Statut.BROUILLON, Rapport.Statut.A_VALIDER]
        ).count(),
    }


@transaction.atomic
def creer_passation(cis, par, *, points: str, materiel_manquant: str = "") -> Passation:
    if not points.strip():
        raise ValidationError("Indiquez les points à transmettre.")
    maintenant = timezone.now()
    etat = etat_pour_passation(cis)
    passation = Passation.objects.create(
        cis=cis,
        creneau=Creneau.objects.filter(planning__cis=cis, debut__lte=maintenant, fin__gt=maintenant).first(),
        horodatage=maintenant,
        auteur=par,
        points=points.strip(),
        materiel_manquant=materiel_manquant.strip(),
        engins_hors_service=[
            {"indicatif": e.indicatif, "statut": e.get_statut_display(), "motif": e.motif_indisponibilite}
            for e in etat["hors_service"]
        ],
        anomalies_ouvertes=etat["anomalies"],
    )
    resume = f"Passation de garde : {points.strip()[:180]}"
    if etat["hors_service"]:
        resume += f" — Hors service : {', '.join(e.indicatif for e in etat['hors_service'])}."
    EvenementMainCourante.objects.create(
        cis=cis, horodatage=maintenant, categorie=EvenementMainCourante.Categorie.PASSATION, texte=resume, auteur=par
    )
    return passation


def accuser_reception(passation: Passation, par) -> Passation:
    if passation.recue_par_id:
        raise ValidationError("Passation déjà reçue.")
    if passation.auteur_id == par.pk:
        raise ValidationError("La garde montante accuse réception, pas la garde descendante.")
    passation.recue_par = par
    passation.recue_le = timezone.now()
    passation.save(update_fields=["recue_par", "recue_le"])
    return passation


# --- Rapports (spec 8.1, 8.4) -----------------------------------------------------------------


def soumettre(rapport: Rapport, par) -> Rapport:
    if rapport.statut != Rapport.Statut.BROUILLON:
        raise ValidationError("Ce rapport n'est pas en rédaction.")
    manquants = [
        nom
        for nom, valeur in (("situation à l'arrivée", rapport.situation), ("actions menées", rapport.actions))
        if not valeur.strip()
    ]
    if manquants:
        raise ValidationError(f"À compléter : {', '.join(manquants)}.")
    rapport.statut = Rapport.Statut.A_VALIDER
    rapport.soumis_le = timezone.now()
    rapport.redacteur = rapport.redacteur or par
    rapport.save(update_fields=["statut", "soumis_le", "redacteur", "modifie_le"])
    notifier(
        utilisateurs_du_cis(rapport.intervention.cis, [Role.CHEF_GARDE]),
        f"Rapport à valider : {rapport.intervention.numero_systel}",
        f"{rapport} attend votre validation.",
        categorie="rapport",
        lien=reverse("registre:rapport", args=[rapport.pk]),
        cle_unicite=f"rapport-a-valider:{rapport.pk}",
        push=False,
        cis=rapport.intervention.cis,
    )
    return rapport


def renvoyer(rapport: Rapport, par, commentaire: str) -> Rapport:
    if rapport.statut != Rapport.Statut.A_VALIDER:
        raise ValidationError("Seul un rapport à valider peut être renvoyé.")
    if not commentaire.strip():
        raise ValidationError("Expliquez ce qu'il faut reprendre.")
    rapport.statut = Rapport.Statut.BROUILLON
    rapport.commentaire_validation = commentaire.strip()[:250]
    rapport.save(update_fields=["statut", "commentaire_validation", "modifie_le"])
    if rapport.redacteur:
        notifier(
            [rapport.redacteur],
            f"Rapport à reprendre : {rapport.intervention.numero_systel}",
            commentaire.strip(),
            categorie="rapport",
            lien=reverse("registre:rapport", args=[rapport.pk]),
            cle_unicite=f"rapport-renvoye:{rapport.pk}:{timezone.now():%Y%m%d%H%M%S}",
            push=False,
        )
    return rapport


def _totaux_consommes(rapport: Rapport | None) -> dict[tuple[int, int], int]:
    totaux: dict[tuple[int, int], int] = defaultdict(int)
    if rapport is None:
        return totaux
    for ligne in rapport.materiels.filter(nature=MaterielRapport.Nature.CONSOMME, emplacement__isnull=False):
        totaux[(ligne.article_id, ligne.emplacement_id)] += ligne.quantite
    return totaux


def _appliquer_materiel(rapport: Rapport, par) -> None:
    actuel = _totaux_consommes(rapport)
    precedent = _totaux_consommes(rapport.precedent)
    from kazern.materiel.models import Article, Emplacement

    for cle in set(actuel) | set(precedent):
        ecart = actuel.get(cle, 0) - precedent.get(cle, 0)
        if not ecart:
            continue
        article, emplacement = Article.objects.get(pk=cle[0]), Emplacement.objects.get(pk=cle[1])
        uid = uuid.uuid5(ESPACE_MOUVEMENTS, f"rapport:{rapport.pk}:{cle[0]}:{cle[1]}")
        libelle = f"Intervention {rapport.intervention.numero_systel}"
        if ecart > 0:
            materiel.enregistrer_mouvement(
                nature=Mouvement.Nature.CONSOMMATION,
                article=article,
                quantite=ecart,
                source=emplacement,
                commentaire=libelle,
                par=par,
                uid=uid,
            )
        else:
            materiel.enregistrer_mouvement(
                nature=Mouvement.Nature.ENTREE,
                article=article,
                quantite=-ecart,
                destination=emplacement,
                commentaire=f"{libelle} : correction du rapport",
                par=par,
                uid=uid,
            )
    for ligne in rapport.materiels.filter(nature=MaterielRapport.Nature.ENDOMMAGE).select_related("article"):
        materiel.creer_anomalie(
            rapport.intervention.cis,
            f"{ligne.article.libelle} endommagé en intervention",
            origine=Anomalie.Origine.RAPPORT,
            reference=f"rapport:{rapport.intervention_id}:{rapport.engin_id}:{ligne.article_id}",
            engin=rapport.engin,
            article=ligne.article,
            description=f"{ligne.quantite} × {ligne.article.libelle} — intervention {rapport.intervention.numero_systel}"
            f"{' : ' + ligne.commentaire if ligne.commentaire else ''}",
            par=par,
        )


@transaction.atomic
def valider(rapport: Rapport, par, commentaire: str = "") -> Rapport:
    rapport = (
        Rapport.objects.select_for_update(of=("self",))
        .select_related("intervention__cis__groupement")
        .get(pk=rapport.pk)
    )
    if rapport.statut != Rapport.Statut.A_VALIDER:
        raise ValidationError("Seul un rapport soumis peut être validé.")
    rapport.statut = Rapport.Statut.VERROUILLE
    rapport.valide_par = par
    rapport.valide_le = timezone.now()
    rapport.commentaire_validation = commentaire.strip()[:250]
    rapport.save(update_fields=["statut", "valide_par", "valide_le", "commentaire_validation", "modifie_le"])
    _appliquer_materiel(rapport, par)
    journaliser(
        EvenementAudit.Action.MODIFICATION,
        acteur=par,
        objet=rapport,
        apres={"statut": "verrouille", "version": rapport.version},
    )
    return rapport


@transaction.atomic
def corriger(rapport: Rapport, par, motif: str) -> Rapport:
    """Correction après verrouillage : nouvelle version annotée, l'ancienne reste consultable."""
    rapport = Rapport.objects.select_for_update(of=("self",)).get(pk=rapport.pk)
    if rapport.statut != Rapport.Statut.VERROUILLE:
        raise ValidationError("Seul un rapport verrouillé se corrige par une nouvelle version.")
    if not motif.strip():
        raise ValidationError("Indiquez le motif de la correction.")
    rapport.statut = Rapport.Statut.REMPLACE
    rapport._remplacement = True
    rapport.save(update_fields=["statut"])
    nouveau = Rapport.objects.create(
        intervention=rapport.intervention,
        engin=rapport.engin,
        version=rapport.version + 1,
        precedent=rapport,
        motif_correction=motif.strip()[:250],
        redacteur=par,
        situation=rapport.situation,
        actions=rapport.actions,
        moyens=rapport.moyens,
        partenaires=list(rapport.partenaires),
        observations=rapport.observations,
        details=dict(rapport.details),
    )
    for v in rapport.victimes.all():
        v.pk = None
        v.rapport = nouveau
        v.save()
    for m in rapport.materiels.all():
        m.pk = None
        m.rapport = nouveau
        m.save()
    journaliser(
        EvenementAudit.Action.CREATION, acteur=par, objet=nouveau, apres={"version": nouveau.version, "motif": motif}
    )
    return nouveau


def redacteurs(rapport: Rapport) -> list:
    """Le chef d'agrès engagé sur l'engin rédige ; à défaut, les chefs de garde."""
    engage = (
        PersonnelEngage.objects.filter(intervention=rapport.intervention, engin=rapport.engin, fonction="chef_agres")
        .select_related("agent__utilisateur")
        .first()
    )
    if engage and engage.agent.utilisateur and engage.agent.utilisateur.is_active:
        return [engage.agent.utilisateur]
    return utilisateurs_du_cis(rapport.intervention.cis, [Role.CHEF_GARDE])


def relancer_rapports(maintenant: datetime | None = None) -> int:
    """Tâche planifiée : relance au délai paramétré (rapport.delai_heures), puis le chef de garde au double."""
    maintenant = maintenant or timezone.now()
    envoyees = 0
    en_cours = Rapport.objects.filter(statut=Rapport.Statut.BROUILLON, relances__lt=2).select_related(
        "intervention__cis__groupement", "engin"
    )
    for rapport in en_cours:
        intervention = rapport.intervention
        delai = timedelta(
            hours=int(
                valeur_parametre(
                    "rapport.delai_heures", intervention.cis, intervention.alerte.date(), DELAI_RAPPORT_HEURES
                )
            )
        )
        reference = intervention.retour or intervention.fin or intervention.alerte
        echeance = reference + delai * (rapport.relances + 1)
        if echeance > maintenant:
            continue
        destinataires = (
            redacteurs(rapport) if rapport.relances == 0 else utilisateurs_du_cis(intervention.cis, [Role.CHEF_GARDE])
        )
        envoyees += len(
            notifier(
                destinataires,
                f"Rapport en retard : {intervention.numero_systel}",
                f"{rapport} n'est pas encore rédigé ({intervention.get_nature_display()}, {intervention.commune}).",
                categorie="rapport",
                lien=reverse("registre:rapport", args=[rapport.pk]),
                cle_unicite=f"relance-rapport:{rapport.pk}:{rapport.relances}",
                push=rapport.relances > 0,
                cis=intervention.cis,
            )
        )
        Rapport.objects.filter(pk=rapport.pk).update(relances=rapport.relances + 1)
    return envoyees


# --- Exploitation : activité et statistiques (spec 8.5) -----------------------------------------


def interventions_validees(qs=None):
    """Interventions dont tous les rapports courants sont verrouillés : elles alimentent l'activité."""
    qs = qs if qs is not None else Intervention.objects.all()
    en_attente = Rapport.objects.filter(
        intervention=OuterRef("pk"), statut__in=[Rapport.Statut.BROUILLON, Rapport.Statut.A_VALIDER]
    )
    verrouille = Rapport.objects.filter(intervention=OuterRef("pk"), statut=Rapport.Statut.VERROUILLE)
    return qs.filter(Exists(verrouille)).exclude(Exists(en_attente))


def periode(debut: date, fin: date) -> tuple[datetime, datetime]:
    return instant_local(debut, time.min), instant_local(fin + timedelta(days=1), time.min)


def total_interventions(cis, debut: date, fin: date) -> int:
    """Nombre d'interventions du centre sur la période, quel que soit leur état (1 requête)."""
    a, b = periode(debut, fin)
    return Intervention.objects.filter(cis=cis, alerte__gte=a, alerte__lt=b).count()


def statistiques(cis, debut: date, fin: date) -> dict:
    a, b = periode(debut, fin)
    toutes = Intervention.objects.filter(cis=cis, alerte__gte=a, alerte__lt=b)
    validees = list(interventions_validees(toutes))
    par_nature = {n: 0 for n in ("sap", "incendie", "avp", "divers")}
    for i in validees:
        par_nature[i.nature] += 1
    delais = [i.delai_arrivee for i in validees if i.delai_arrivee is not None]
    durees = [i.duree_totale for i in validees if i.duree_totale is not None]
    agents = (
        PersonnelEngage.objects.filter(intervention__in=validees)
        .values("agent_id", "agent__nom", "agent__prenom")
        .annotate(n=Count("id"))
        .order_by("-n", "agent__nom")
    )
    minutes = defaultdict(int)
    for p in PersonnelEngage.objects.filter(intervention__in=validees).select_related("intervention"):
        minutes[p.agent_id] += p.intervention.duree_totale or 0
    return {
        "total": toutes.count(),
        "validees": len(validees),
        "par_nature": par_nature,
        "delai_moyen": round(sum(delais) / len(delais)) if delais else None,
        "duree_moyenne": round(sum(durees) / len(durees)) if durees else None,
        "agents": [dict(a, heures=round(minutes[a["agent_id"]] / 60, 1)) for a in agents[:15]],
    }


def activite_agent(agent, debut: date, fin: date) -> dict:
    a, b = periode(debut, fin)
    validees = interventions_validees(Intervention.objects.filter(alerte__gte=a, alerte__lt=b, personnel__agent=agent))
    minutes = sum(i.duree_totale or 0 for i in validees)
    return {"interventions": validees.count(), "heures": round(minutes / 60, 1)}


def rapports_a_traiter(cis_ids) -> dict:
    base = Rapport.objects.filter(intervention__cis_id__in=cis_ids)
    return {
        "brouillons": base.filter(statut=Rapport.Statut.BROUILLON).count(),
        "a_valider": base.filter(statut=Rapport.Statut.A_VALIDER).count(),
        "en_retard": base.filter(statut=Rapport.Statut.BROUILLON, relances__gt=0).count(),
    }


def chercher(qs, texte: str):
    texte = texte.strip()
    if not texte:
        return qs
    return qs.filter(Q(numero_systel__icontains=texte) | Q(commune__icontains=texte) | Q(adresse__icontains=texte))
