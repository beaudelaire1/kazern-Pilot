"""Lectures du personnel, toujours filtrées par périmètre (spec 1.3, 21.2)."""

from datetime import date

from dateutil.relativedelta import relativedelta
from django.db.models import BooleanField, Case, Exists, OuterRef, Q, QuerySet, Value, When
from django.utils import timezone

from kazern.comptes.models import Role
from kazern.comptes.perimetre import cis_accessibles

from .models import AffectationCIS, Agent, Aptitude

ROLES_COORDONNEES = (Role.GESTIONNAIRE_RH, Role.CHEF_CENTRE, Role.CHEF_GARDE)
ROLES_GESTION_RH = (Role.GESTIONNAIRE_RH, Role.CHEF_CENTRE)
ROLES_VOIR_APTITUDE = (Role.REFERENT_APTITUDE, Role.GESTIONNAIRE_RH, Role.CHEF_CENTRE)


def affectations_en_cours(a_la_date: date | None = None) -> Q:
    jour = a_la_date or timezone.localdate()
    return Q(affectations__debut__lte=jour, affectations__cis__actif=True, affectations__cis__groupement__actif=True) & (
        Q(affectations__fin__isnull=True) | Q(affectations__fin__gte=jour)
    )


def agents_du_cis(cis_ids, a_la_date: date | None = None) -> QuerySet[Agent]:
    return (
        Agent.objects.filter(affectations_en_cours(a_la_date), affectations__cis_id__in=cis_ids)
        .distinct()
        .select_related("grade")
    )


def agents_visibles(utilisateur, roles=None) -> QuerySet[Agent]:
    """Agents affectés à un CIS du périmètre, plus soi-même."""
    if not _compte_actif(utilisateur):
        return Agent.objects.none()
    cis_ids = cis_accessibles(utilisateur, roles)
    visibles = affectations_en_cours() & Q(affectations__cis_id__in=cis_ids)
    if roles is None or Role.AGENT in roles:
        visibles |= Q(utilisateur=utilisateur)
    return Agent.objects.filter(visibles).distinct().select_related("grade")


def cis_de_l_agent(agent: Agent, a_la_date: date | None = None) -> set[int]:
    jour = a_la_date or timezone.localdate()
    return set(
        AffectationCIS.objects.filter(agent=agent, debut__lte=jour, cis__actif=True, cis__groupement__actif=True)
        .filter(Q(fin__isnull=True) | Q(fin__gte=jour))
        .values_list("cis_id", flat=True)
    )


def _compte_actif(utilisateur) -> bool:
    return bool(getattr(utilisateur, "is_authenticated", False) and utilisateur.is_active)


def peut_agir_sur_agent(utilisateur, agent: Agent, roles) -> bool:
    """Habilitation datée sur un CIS de l'agent, sans exception pour sa propre fiche."""
    return _compte_actif(utilisateur) and bool(cis_de_l_agent(agent) & cis_accessibles(utilisateur, roles))


def peut_voir(utilisateur, agent: Agent, roles) -> bool:
    if not _compte_actif(utilisateur):
        return False
    return agent.utilisateur_id == utilisateur.id or peut_agir_sur_agent(utilisateur, agent, roles)


def peut_voir_coordonnees(utilisateur, agent: Agent) -> bool:
    return peut_voir(utilisateur, agent, ROLES_COORDONNEES)


def annoter_droit_coordonnees(agents: QuerySet[Agent], utilisateur) -> QuerySet[Agent]:
    """Même politique que la fiche, en une requête pour les listes et exports."""
    if not _compte_actif(utilisateur):
        return agents.annotate(voir_coordonnees=Value(False, output_field=BooleanField()))
    jour = timezone.localdate()
    affectations = AffectationCIS.objects.filter(
        agent_id=OuterRef("pk"), cis_id__in=cis_accessibles(utilisateur, ROLES_COORDONNEES), debut__lte=jour
    ).filter(Q(fin__isnull=True) | Q(fin__gte=jour))
    return agents.annotate(
        voir_coordonnees=Case(
            When(utilisateur_id=utilisateur.pk, then=Value(True)),
            default=Exists(affectations),
            output_field=BooleanField(),
        )
    )


def peut_gerer(utilisateur, agent: Agent) -> bool:
    return peut_agir_sur_agent(utilisateur, agent, ROLES_GESTION_RH)


def aptitude_courante(agent: Agent, a_la_date: date | None = None) -> Aptitude | None:
    jour = a_la_date or timezone.localdate()
    return agent.aptitudes.filter(decide_le__lte=jour).order_by("-decide_le", "-saisi_le").first()


# --- Échéances (spec 2.4) ---------------------------------------------------------------------


def echeances(agents, horizon_jours: int = 120, a_la_date: date | None = None, *, regles=None) -> list[dict]:
    """Toutes les échéances à venir (ou dépassées) : aptitudes, visites, permis, engagements, recyclages.

    `regles` (règles de compétences du SDIS) évite de les relire quand l'appelant les a déjà.
    """
    from kazern.competences.eligibilite import date_expiration
    from kazern.competences.models import CompetenceAgent
    from kazern.competences.selectors import charger_regles

    jour = a_la_date or timezone.localdate()
    limite = jour + relativedelta(days=horizon_jours)
    agents = list(agents)
    ids = [a.id for a in agents]
    resultat = []

    def ajouter(agent, nature, libelle, echeance, lien=""):
        if echeance and echeance <= limite:
            resultat.append(
                {
                    "agent": agent,
                    "nature": nature,
                    "libelle": libelle,
                    "date": echeance,
                    "jours": (echeance - jour).days,
                    "lien": lien,
                }
            )

    par_id = {a.id: a for a in agents}
    vus = set()
    for apt in Aptitude.objects.filter(agent_id__in=ids).order_by("agent_id", "-decide_le", "-saisi_le"):
        if apt.agent_id in vus:
            continue
        vus.add(apt.agent_id)
        ajouter(par_id[apt.agent_id], "aptitude", "Fin de validité de l'aptitude", apt.valide_jusqu_au)
        ajouter(par_id[apt.agent_id], "visite", "Prochaine visite d'aptitude", apt.prochaine_visite)
    for agent in agents:
        for titre in agent.titres.all():
            ajouter(agent, "titre", f"{titre.type.libelle} — fin de validité", titre.valide_jusqu_au)
        engagement = agent.engagements.first()
        if engagement:
            ajouter(agent, "engagement", "Fin d'engagement", engagement.fin)
    if agents:
        if regles is None:
            regles = charger_regles(agents[0].sdis_id)
        for ca in CompetenceAgent.objects.filter(agent_id__in=ids, suspendue=False).select_related("competence"):
            regle = regles.get(ca.competence_id)
            if regle:
                from kazern.competences.eligibilite import CompetenceDetenue

                expiration = date_expiration(
                    CompetenceDetenue(ca.competence_id, ca.obtenue_le, ca.derniere_validation), regle
                )
                ajouter(par_id[ca.agent_id], "recyclage", f"Recyclage {ca.competence.libelle}", expiration)
    return sorted(resultat, key=lambda e: (e["date"], e["agent"].nom))
