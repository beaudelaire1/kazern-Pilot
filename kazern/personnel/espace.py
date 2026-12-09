"""Espace du sapeur : ses compétences, ses obligations, et leur synthèse par grade.

Les états d'une obligation, tels que le sapeur et ses chefs les lisent :
- « en cours » : à jour ;
- « à venir » : l'échéance tombe dans les 90 jours (60 pour l'aptitude) ;
- « à refaire » : l'échéance est passée ou la formation de maintien est insuffisante ;
- « invalide » : inaptitude, compétence suspendue, ou aucune décision d'aptitude.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.utils import timezone

from kazern.competences import eligibilite as elig
from kazern.competences.models import Competence
from kazern.competences.selectors import charger_contextes, charger_regles

from .models import Agent, StatutAptitude

EN_COURS, A_VENIR, A_REFAIRE, INVALIDE = "en_cours", "a_venir", "a_refaire", "invalide"
ETATS = {
    EN_COURS: ("En cours", "ok"),
    A_VENIR: ("À venir", "attente"),
    A_REFAIRE: ("À refaire", "alerte"),
    INVALIDE: ("Invalide", "alerte"),
}
ORDRE_ETATS = (INVALIDE, A_REFAIRE, A_VENIR, EN_COURS)
HORIZON = timedelta(days=90)
HORIZON_APTITUDE = timedelta(days=60)
INAPTITUDES = (StatutAptitude.INAPTE_TEMPORAIRE, StatutAptitude.INAPTE_DEFINITIF)


@dataclass
class Obligation:
    nature: str  # visite, aptitude, fmpa, recyclage, titre, engagement
    libelle: str
    etat: str
    detail: str = ""
    echeance: date | None = None
    progression: tuple[float, float] | None = None  # (fait, requis) pour la FMPA

    @property
    def libelle_etat(self):
        return ETATS[self.etat][0]

    @property
    def classe_etat(self):
        return ETATS[self.etat][1]


def _selon_echeance(echeance: date | None, jour: date, horizon=HORIZON) -> str:
    if echeance is None:
        return EN_COURS
    if echeance < jour:
        return A_REFAIRE
    if echeance <= jour + horizon:
        return A_VENIR
    return EN_COURS


def _aptitude_courante(ctx: elig.ContexteAgent, jour: date):
    passees = [a for a in ctx.aptitudes if a.decide_le <= jour]
    return max(passees, key=lambda a: a.decide_le) if passees else None


def obligations_competences(ctx, regles, jour: date) -> list:
    """Recyclages (validité) et formations de maintien des acquis (FMPA), sans aucune requête."""
    resultat = []
    for competence_id, detenue in ctx.competences.items():
        regle = regles.get(competence_id)
        if regle is None or detenue.obtenue_le > jour:
            continue
        if detenue.suspendue:
            resultat.append(Obligation("recyclage", regle.libelle, INVALIDE, "Compétence suspendue"))
            continue
        expiration = elig.date_expiration(detenue, regle)
        if expiration:
            etat = _selon_echeance(expiration, jour)
            detail = (
                f"Expiré le {expiration:%d/%m/%Y}" if etat == A_REFAIRE else f"Valide jusqu’au {expiration:%d/%m/%Y}"
            )
            resultat.append(Obligation("recyclage", f"Recyclage {regle.libelle}", etat, detail, expiration))
        if regle.fmpa_heures:
            faites = elig.heures_maintien(ctx, regle, jour)
            requises = regle.fmpa_heures
            resultat.append(
                Obligation(
                    "fmpa",
                    f"FMPA {regle.libelle}",
                    EN_COURS if faites >= requises else A_REFAIRE,
                    f"{faites:g} h sur {requises:g} h sur {regle.fmpa_periode_mois} mois glissants",
                    None,
                    (float(faites), float(requises)),
                )
            )
    return resultat


def obligations(agent: Agent, jour: date | None = None, *, ctx=None, regles=None, prochaine_visite=None) -> list:
    """Toutes les obligations de l'agent, les plus urgentes d'abord."""
    jour = jour or timezone.localdate()
    ctx = ctx or charger_contextes([agent.id])[agent.id]
    regles = regles or charger_regles(agent.sdis_id)
    resultat = []

    # Aptitude médicale (visite médicale d'aptitude) : décision seule, jamais de détail médical.
    aptitude = _aptitude_courante(ctx, jour)
    if aptitude is None:
        resultat.append(Obligation("aptitude", "Aptitude médicale", INVALIDE, "Aucune décision d'aptitude"))
    elif aptitude.statut in INAPTITUDES:
        resultat.append(Obligation("aptitude", "Aptitude médicale", INVALIDE, StatutAptitude(aptitude.statut).label))
    else:
        etat = _selon_echeance(aptitude.valide_jusqu_au, jour, HORIZON_APTITUDE)
        detail = StatutAptitude(aptitude.statut).label
        if aptitude.valide_jusqu_au:
            detail += f", jusqu'au {aptitude.valide_jusqu_au:%d/%m/%Y}"
        resultat.append(Obligation("aptitude", "Aptitude médicale", etat, detail, aptitude.valide_jusqu_au))
    if prochaine_visite is None:
        derniere = agent.aptitudes.order_by("-decide_le", "-saisi_le").first()
        prochaine_visite = derniere.prochaine_visite if derniere else None
    if prochaine_visite:
        resultat.append(
            Obligation(
                "visite",
                "Visite médicale d'aptitude (VMA)",
                _selon_echeance(prochaine_visite, jour, HORIZON_APTITUDE),
                f"Prévue le {prochaine_visite:%d/%m/%Y}",
                prochaine_visite,
            )
        )

    resultat.extend(obligations_competences(ctx, regles, jour))

    # Permis et habilitations à durée limitée.
    for type_id, validite in ctx.titres.items():
        if validite:
            etat = _selon_echeance(validite, jour)
            resultat.append(
                Obligation(
                    "titre",
                    ctx.libelles_titres.get(type_id, "Permis"),
                    etat,
                    f"{'Expiré le' if etat == A_REFAIRE else 'Valide jusqu’au'} {validite:%d/%m/%Y}",
                    validite,
                )
            )

    # Engagement des sapeurs-pompiers volontaires.
    engagement = agent.engagements.first() if hasattr(agent, "engagements") else None
    if engagement and engagement.fin:
        etat = _selon_echeance(engagement.fin, jour)
        resultat.append(
            Obligation(
                "engagement",
                "Engagement SPV",
                etat,
                f"{'Terminé le' if etat == A_REFAIRE else 'Jusqu’au'} {engagement.fin:%d/%m/%Y}",
                engagement.fin,
            )
        )
    return sorted(resultat, key=lambda o: (ORDRE_ETATS.index(o.etat), o.echeance or date.max, o.libelle))


def regrouper(liste) -> list[dict]:
    """Obligations groupées par état, dans l'ordre d'urgence, pour l'affichage."""
    groupes = defaultdict(list)
    for o in liste:
        groupes[o.etat].append(o)
    return [
        {"etat": etat, "libelle": ETATS[etat][0], "classe": ETATS[etat][1], "obligations": groupes[etat]}
        for etat in ORDRE_ETATS
        if groupes[etat]
    ]


def competences(agent: Agent, jour: date | None = None, *, ctx=None, regles=None) -> list[dict]:
    """Compétences détenues, avec leur état et la précision lisible (expiration, FMPA)."""
    jour = jour or timezone.localdate()
    ctx = ctx or charger_contextes([agent.id])[agent.id]
    regles = regles or charger_regles(agent.sdis_id)
    fiches = {c.id: c for c in Competence.objects.filter(id__in=list(ctx.competences))}
    lignes = []
    for competence_id, detenue in ctx.competences.items():
        regle = regles.get(competence_id)
        competence = fiches.get(competence_id)
        if regle is None or competence is None:
            continue
        etat, precision = elig.etat_competence(ctx, regle, regles, jour)
        lignes.append(
            {
                "competence": competence,
                "etat": etat,
                "libelle_etat": elig.LIBELLES_ETATS[etat],
                "precision": precision,
                "obtenue_le": detenue.obtenue_le,
                "derniere_validation": detenue.derniere_validation,
            }
        )
    ordre = (elig.EXPIREE, elig.SUSPENDUE, elig.A_MAINTENIR, elig.VALIDE)
    return sorted(
        lignes,
        key=lambda x: (
            ordre.index(x["etat"]) if x["etat"] in ordre else 9,
            x["competence"].get_categorie_display(),
            x["competence"].libelle,
        ),
    )


def postes_tenables(agent: Agent, cis_ids, instant=None) -> list[dict]:
    """Pour chaque type d'engin des centres de l'agent : les postes qu'il peut tenir maintenant."""
    from kazern.materiel.models import Engin, PosteArmement
    from kazern.planning.selectors import exigence_du_poste

    instant = instant or timezone.now()
    # Contexte et règles chargés une fois : l'évaluation de chaque poste ne fait plus de requête.
    ctx = charger_contextes([agent.id], instant, instant)[agent.id]
    regles = charger_regles(agent.sdis_id)
    types = (
        Engin.objects.filter(cis_id__in=cis_ids).exclude(statut="reforme").values_list("type_id", flat=True).distinct()
    )
    postes = (
        PosteArmement.objects.filter(type_engin_id__in=list(types))
        .select_related("type_engin")
        .prefetch_related("competences", "titres")
        .order_by("type_engin__code", "ordre")
    )
    par_type = {}
    for poste in postes:
        verdict = elig.evaluer(ctx, exigence_du_poste(poste), instant, instant, regles)
        par_type.setdefault(poste.type_engin, []).append(
            {"poste": poste, "eligible": verdict.eligible, "motif": verdict.motifs[0] if verdict.motifs else ""}
        )
    return [{"type": t, "postes": p, "tenables": sum(x["eligible"] for x in p)} for t, p in par_type.items()]


# --- Synthèse par grade (chefs de garde, chefs de centre, RH) ------------------------------------


@dataclass
class LigneGrade:
    grade: str
    ordre: int
    effectif: int = 0
    competences_a_jour: int = 0
    aptes: int = 0
    en_retard: int = 0
    agents_en_retard: list = field(default_factory=list)

    def taux(self, valeur):
        return round(100 * valeur / self.effectif) if self.effectif else 0

    @property
    def taux_competences(self):
        return self.taux(self.competences_a_jour)

    @property
    def taux_aptes(self):
        return self.taux(self.aptes)

    @property
    def taux_retard(self):
        return self.taux(self.en_retard)


def par_grade(agents, jour: date | None = None) -> list[LigneGrade]:
    """Effectifs, compétences à jour, aptitudes et obligations en retard, grade par grade."""
    jour = jour or timezone.localdate()
    agents = list(agents)
    if not agents:
        return []
    regles = charger_regles(agents[0].sdis_id)
    contextes = charger_contextes([a.id for a in agents])
    visites = {}
    from .models import Aptitude

    for apt in Aptitude.objects.filter(agent_id__in=[a.id for a in agents]).order_by(
        "agent_id", "-decide_le", "-saisi_le"
    ):
        visites.setdefault(apt.agent_id, apt.prochaine_visite)
    lignes = {}
    for agent in agents:
        grade = agent.grade
        cle = grade.pk if grade else 0
        ligne = lignes.setdefault(
            cle, LigneGrade(grade.libelle if grade else "Sans grade", grade.ordre if grade else 999)
        )
        ctx = contextes[agent.id]
        ligne.effectif += 1
        etats = [elig.etat_competence(ctx, regles[cid], regles, jour)[0] for cid in ctx.competences if cid in regles]
        if all(e == elig.VALIDE for e in etats):
            ligne.competences_a_jour += 1
        aptitude = _aptitude_courante(ctx, jour)
        if (
            aptitude
            and aptitude.statut not in INAPTITUDES
            and (aptitude.valide_jusqu_au is None or aptitude.valide_jusqu_au >= jour)
        ):
            ligne.aptes += 1
        liste = obligations(agent, jour, ctx=ctx, regles=regles, prochaine_visite=visites.get(agent.id) or False)
        if any(o.etat in (A_REFAIRE, INVALIDE) for o in liste):
            ligne.en_retard += 1
            ligne.agents_en_retard.append(agent)
    return sorted(lignes.values(), key=lambda x: (x.ordre, x.grade))
