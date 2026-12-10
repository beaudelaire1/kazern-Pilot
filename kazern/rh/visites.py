"""Visites médicales d'aptitude : échéances, rendez-vous, convocation, résultat.

Le module ne lit que la décision d'aptitude et ses dates. Le détail (fonctions interdites) reste
au référent aptitude, qui seul saisit le résultat (kazern.personnel.services.saisir_aptitude).
"""

from dataclasses import dataclass
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.personnel.models import Aptitude, StatutAptitude

from .models import VisiteMedicale

Action = EvenementAudit.Action
ECHUE, SOUS_30, SOUS_60, A_JOUR = "echue", "30", "60", "a_jour"
LIBELLES = {ECHUE: "Échue", SOUS_30: "Dans les 30 jours", SOUS_60: "Dans les 60 jours", A_JOUR: "À jour"}
ETATS_PASTILLE = {ECHUE: "alerte", SOUS_30: "attente", SOUS_60: "a_faire", A_JOUR: "ok"}


@dataclass
class SuiviVisite:
    agent: object
    decision: str  # libellé de la décision, jamais de détail
    decide_le: date | None
    valide_jusqu_au: date | None
    echeance: date | None
    jours: int | None
    categorie: str
    planifiee: VisiteMedicale | None
    aptitude: Aptitude | None = None  # décision complète : réservée aux écrans du référent aptitude

    @property
    def libelle(self):
        return LIBELLES[self.categorie]

    @property
    def pastille(self):
        return ETATS_PASTILLE[self.categorie]


def echeance_de(aptitude: Aptitude | None) -> date | None:
    """La première de la prochaine visite prévue et de la fin de validité de l'aptitude."""
    if aptitude is None:
        return None
    dates = [d for d in (aptitude.prochaine_visite, aptitude.valide_jusqu_au) if d]
    return min(dates) if dates else None


def categorie(echeance: date | None, jour: date, a_une_decision: bool) -> str:
    if not a_une_decision or (echeance is not None and echeance <= jour):
        return ECHUE
    if echeance is None:
        return A_JOUR
    jours = (echeance - jour).days
    return SOUS_30 if jours <= 30 else SOUS_60 if jours <= 60 else A_JOUR


def suivi(agents, jour: date | None = None, *, dernieres: dict[int, Aptitude] | None = None) -> list[SuiviVisite]:
    """Situation de chaque agent, les plus urgents d'abord.

    `dernieres` : dernière décision de chaque agent, quand l'appelant l'a déjà lue.
    """
    jour = jour or timezone.localdate()
    agents = list(agents)
    ids = [a.id for a in agents]
    if dernieres is None:
        dernieres = {}
        for aptitude in Aptitude.objects.filter(agent_id__in=ids, decide_le__lte=jour).order_by(
            "agent_id", "-decide_le", "-saisi_le"
        ):
            dernieres.setdefault(aptitude.agent_id, aptitude)
    planifiees: dict[int, VisiteMedicale] = {}
    for visite in VisiteMedicale.objects.filter(
        agent_id__in=ids, etat=VisiteMedicale.Etat.PLANIFIEE, rendez_vous__gte=timezone.now()
    ).order_by("rendez_vous"):
        planifiees.setdefault(visite.agent_id, visite)
    lignes = []
    for agent in agents:
        aptitude = dernieres.get(agent.id)
        echeance = echeance_de(aptitude)
        lignes.append(
            SuiviVisite(
                agent=agent,
                decision=StatutAptitude(aptitude.statut).label if aptitude else "Aucune décision",
                decide_le=aptitude.decide_le if aptitude else None,
                valide_jusqu_au=aptitude.valide_jusqu_au if aptitude else None,
                echeance=echeance,
                jours=(echeance - jour).days if echeance else None,
                categorie=categorie(echeance, jour, aptitude is not None),
                planifiee=planifiees.get(agent.id),
                aptitude=aptitude,
            )
        )
    ordre = (ECHUE, SOUS_30, SOUS_60, A_JOUR)
    return sorted(lignes, key=lambda s: (ordre.index(s.categorie), s.echeance or date.min, s.agent.nom))


def _instantane(visite: VisiteMedicale) -> dict:
    return {
        "agent": visite.agent_id,
        "nature": visite.nature,
        "rendez_vous": visite.rendez_vous.isoformat(),
        "lieu": visite.lieu,
        "etat": visite.etat,
    }


def planifier(visite: VisiteMedicale, par) -> VisiteMedicale:
    if visite.rendez_vous < timezone.now() and visite.etat == VisiteMedicale.Etat.PLANIFIEE and not visite.pk:
        raise ValidationError("Le rendez-vous est déjà passé.")
    avant = _instantane(VisiteMedicale.objects.get(pk=visite.pk)) if visite.pk else None
    if not visite.pk:
        visite.cree_par = par
    visite.full_clean()
    with transaction.atomic():
        visite.save()
        journaliser(
            Action.MODIFICATION if avant else Action.CREATION,
            acteur=par,
            objet=visite,
            avant=avant,
            apres=_instantane(visite),
        )
    return visite


def changer_etat(visite: VisiteMedicale, etat: str, par) -> None:
    if visite.etat != VisiteMedicale.Etat.PLANIFIEE:
        raise ValidationError("Cette visite est déjà close.")
    if etat not in (VisiteMedicale.Etat.ANNULEE, VisiteMedicale.Etat.NON_PRESENTE):
        raise ValidationError("Changement d'état impossible.")
    avant = _instantane(visite)
    visite.etat = etat
    visite.save(update_fields=["etat", "modifie_le"])
    journaliser(Action.MODIFICATION, acteur=par, objet=visite, avant=avant, apres=_instantane(visite))


def generer_convocation(visite: VisiteMedicale, par):
    """Brouillon de convocation (application documents), à relire puis diffuser à l'agent."""
    from kazern.documents import services as documents
    from kazern.documents.models import DocumentCIS

    if not documents.peut_rediger(par, "convocation", visite.cis):
        raise PermissionError("Rédaction des convocations réservée.")
    if visite.convocation_id:
        return visite.convocation
    rendez_vous = timezone.localtime(visite.rendez_vous)
    document = documents.enregistrer_brouillon(
        DocumentCIS(
            cis=visite.cis,
            type="convocation",
            objet=visite.get_nature_display(),
            date_document=timezone.localdate(),
            agent_concerne=visite.agent,
            champs={
                "rendez_vous": rendez_vous.strftime("%Y-%m-%dT%H:%M"),
                "lieu": visite.lieu,
                "motif": visite.get_nature_display(),
                "a_prevoir": "Carnet de vaccination, lunettes ou lentilles de vue.",
            },
            corps=documents.TYPES["convocation"].trame,
            signataire=documents.nom_affiche(par),
        ),
        par,
    )
    visite.convocation = document
    visite.save(update_fields=["convocation", "modifie_le"])
    journaliser(Action.MODIFICATION, acteur=par, objet=visite, apres={"convocation": document.pk})
    return document


@transaction.atomic
def enregistrer_resultat(visite: VisiteMedicale, par, **decision) -> Aptitude:
    """Résultat de la visite, par le référent aptitude seul (contrôle dans saisir_aptitude)."""
    from kazern.personnel import services as personnel

    if visite.etat != VisiteMedicale.Etat.PLANIFIEE:
        raise ValidationError("Cette visite est déjà close.")
    aptitude = personnel.saisir_aptitude(visite.agent, par, **decision)
    visite.aptitude = aptitude
    visite.etat = VisiteMedicale.Etat.REALISEE
    visite.save(update_fields=["aptitude", "etat", "modifie_le"])
    journaliser(Action.MODIFICATION, acteur=par, objet=visite, apres={"etat": visite.etat, "aptitude": aptitude.pk})
    return aptitude


def rendez_vous_par_defaut(jour: date | None = None) -> datetime:
    jour = jour or timezone.localdate()
    return timezone.make_aware(datetime.combine(jour, datetime.min.time()).replace(hour=8))
