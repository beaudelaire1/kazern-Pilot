"""Vues du planning des gardes (spec 4) : fines, contrôle rôle + périmètre systématique."""

from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.temps import fuseau
from kazern.core.vues import choisir_cis, refuser
from kazern.materiel.models import Engin, PosteArmement
from kazern.organisation.models import CIS
from kazern.personnel.models import Agent
from kazern.personnel.selectors import cis_de_l_agent

from . import forms, garde_du_jour, selectors, services
from .garde_du_jour import ROLES_PLANIFICATION
from .models import (
    AffectationGarde,
    Creneau,
    Cycle,
    Disponibilite,
    Echange,
    Equipe,
    IndisponibiliteGarde,
    JetonCalendrier,
    ModeleCreneau,
    Planning,
)
from .regles import regles as regles_planning

ROLES_VALIDATION_ECHANGE = (Role.CHEF_CENTRE, Role.CHEF_GARDE, Role.ADMINISTRATEUR)
ROLES_PREVISIONS = (Role.CHEF_CENTRE, Role.CHEF_GARDE, Role.ADMINISTRATEUR)
MOIS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
JOURS_COURTS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]


# --- Outils ---------------------------------------------------------------------------------------


def _mois(request) -> date:
    try:
        annee, mois = request.GET.get("mois", "").split("-")
        return date(int(annee), int(mois), 1)
    except (ValueError, TypeError):
        return timezone.localdate().replace(day=1)


def _jour(request) -> date:
    try:
        return date.fromisoformat(request.GET.get("jour", ""))
    except ValueError:
        return timezone.localdate()


def libelle_mois(mois: date) -> str:
    return f"{MOIS[mois.month - 1]} {mois.year}"


def _agent_connecte(request) -> Agent | None:
    return Agent.objects.filter(utilisateur=request.user).select_related("grade").first()


def _cis(request, roles=None) -> tuple[CIS, list[CIS]]:
    return choisir_cis(request, roles)


def _exiger(request, roles, cis_id, objet=None):
    if not a_role(request.user, roles, cis_id):
        refuser(request, "rôle insuffisant pour ce centre", objet)


def _peut_planifier(request, cis_id) -> bool:
    return a_role(request.user, ROLES_PLANIFICATION, cis_id)


def _erreurs(request, erreur: services.ErreurPlanning):
    for motif in erreur.motifs:
        messages.error(request, motif[:1].upper() + motif[1:])


# --- Calendrier mensuel du centre (spec 4.6, 19.6) --------------------------------------------------


@login_required
def calendrier(request):
    cis, centres = _cis(request)
    mois = _mois(request)
    planifier = _peut_planifier(request, cis.pk)
    planning = Planning.objects.filter(cis=cis, mois=mois).first()
    if planning and planning.etat == Planning.Etat.BROUILLON and not planifier:
        planning = None  # un brouillon n'est visible que du chef de centre
    regles = regles_planning(cis, mois)
    semaines = selectors.grille_mensuelle(planning, regles.feries_locaux) if planning else []
    cases = [c for s in semaines for j in s if j.dans_le_mois for c in j.cases]
    contexte = {
        "cis": cis,
        "centres": centres,
        "mois": mois,
        "libelle_mois": libelle_mois(mois),
        "precedent": mois - relativedelta(months=1),
        "suivant": mois + relativedelta(months=1),
        "planning": planning,
        "semaines": semaines,
        "jours_courts": JOURS_COURTS,
        "planifier": planifier,
        "modeles_actifs": ModeleCreneau.objects.filter(cis=cis, actif=True).exists(),
        "synthese": {
            "creneaux": len(cases),
            "complets": sum(c.etat == "ok" for c in cases),
            "partiels": sum(c.etat == "attente" for c in cases),
            "critiques": sum(c.etat == "alerte" for c in cases),
            "postes": sum(c.total for c in cases),
            "pourvus": sum(c.pourvus for c in cases),
        },
        "limite_dispos": services.date_limite_disponibilites(cis, mois),
    }
    return render(request, "planning/calendrier.html", contexte)


@login_required
@require_POST
def creer_planning(request):
    cis, _ = _cis(request, ROLES_PLANIFICATION)
    _exiger(request, ROLES_PLANIFICATION, cis.pk)
    mois = _mois(request) if request.GET.get("mois") else date.fromisoformat(request.POST["mois"] + "-01")
    planning = services.creer_planning(cis, mois)
    messages.success(request, f"Planning de {libelle_mois(mois)} prêt : {planning.creneaux.count()} créneaux.")
    return redirect(f"{reverse('planning:calendrier')}?cis={cis.pk}&mois={mois:%Y-%m}")


def _planning(request, pk, roles=ROLES_PLANIFICATION) -> Planning:
    planning = get_object_or_404(Planning.objects.select_related("cis__groupement"), pk=pk)
    _exiger(request, roles, planning.cis_id, planning)
    return planning


@login_required
def generation(request, pk):
    """Aperçu de la proposition automatique : aucune écriture avant validation (spec 4.3, 21.5)."""
    planning = _planning(request, pk)
    if request.method == "POST":
        if planning.etat == Planning.Etat.VERROUILLE:
            messages.error(request, "Planning verrouillé.")
        else:
            proposition = services.appliquer_proposition(planning, request.user)
            messages.success(
                request,
                f"{len(proposition.affectations)} affectations enregistrées ; {len(proposition.non_pourvus)} postes restent à pourvoir.",
            )
        return redirect(f"{reverse('planning:calendrier')}?cis={planning.cis_id}&mois={planning.mois:%Y-%m}")
    proposition = services.generer_proposition(planning)
    creneaux = {c.id: c for c in planning.creneaux.select_related("modele")}
    agents = {
        a.id: a
        for a in Agent.objects.filter(pk__in={p.agent_id for p in proposition.affectations}).select_related("grade")
    }
    engins = {e.id: e for e in Engin.objects.filter(cis=planning.cis)}
    postes = {p.id: p for p in PosteArmement.objects.filter(type_engin__sdis=planning.cis.groupement.sdis_id)}
    par_creneau: dict[int, dict] = {}
    for p in proposition.affectations:
        bloc = par_creneau.setdefault(p.creneau_id, {"creneau": creneaux[p.creneau_id], "lignes": [], "manques": []})
        bloc["lignes"].append((engins[p.engin_id], postes[p.poste_id], agents[p.agent_id]))
    for creneau_id, engin_id, poste_id, raison in proposition.non_pourvus:
        bloc = par_creneau.setdefault(creneau_id, {"creneau": creneaux[creneau_id], "lignes": [], "manques": []})
        bloc["manques"].append((engins[engin_id], postes[poste_id], raison))
    blocs = sorted(par_creneau.values(), key=lambda b: b["creneau"].debut)
    charge: dict[int, int] = {}
    for p in proposition.affectations:
        charge[p.agent_id] = charge.get(p.agent_id, 0) + 1
    return render(
        request,
        "planning/generation.html",
        {
            "planning": planning,
            "libelle_mois": libelle_mois(planning.mois),
            "blocs": blocs,
            "nb_affectations": len(proposition.affectations),
            "nb_manques": len(proposition.non_pourvus),
            "charge": sorted(((agents[a], n) for a, n in charge.items()), key=lambda x: (-x[1], x[0].nom)),
        },
    )


@login_required
@require_POST
def publier(request, pk):
    planning = _planning(request, pk)
    try:
        notifies = services.publier(planning, request.user)
        messages.success(request, f"Planning publié. {notifies} agents prévenus.")
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    return redirect(f"{reverse('planning:calendrier')}?cis={planning.cis_id}&mois={planning.mois:%Y-%m}")


# --- Créneau : armement et affectation manuelle (spec 4.3, 4.4) --------------------------------


def _creneau(request, pk) -> Creneau:
    creneau = get_object_or_404(Creneau.objects.select_related("modele", "planning__cis"), pk=pk)
    cis_id = creneau.planning.cis_id
    if cis_id not in cis_accessibles(request.user):
        refuser(request, "créneau hors périmètre", creneau)
    if creneau.planning.etat == Planning.Etat.BROUILLON and not _peut_planifier(request, cis_id):
        raise Http404
    return creneau


@login_required
def creneau(request, pk):
    creneau = _creneau(request, pk)
    engins, renforts = selectors.armement(creneau)
    return render(
        request,
        "planning/creneau.html",
        {
            "creneau": creneau,
            "engins": engins,
            "renforts": renforts,
            # POJ par type d'engin (H3) : effectif attendu, affecté et manquant sur ce créneau.
            "poj": selectors.couverture_poj(creneau.planning.cis_id, [creneau]),
            "planifier": garde_du_jour.peut_modifier(request.user, creneau) and not services.est_verrouille(creneau),
            # RF-35 : présent mais indisponible, déclaré pendant la garde du jour.
            "declarer": garde_du_jour.peut_declarer(request.user, creneau),
            "motifs_indisponibilite": IndisponibiliteGarde.Motif.choices,
            "verrouille": services.est_verrouille(creneau),
        },
    )


def _exiger_modification(request, creneau, objet=None):
    """Planificateur, ou chef de garde sur la garde du jour (RF-35)."""
    if not garde_du_jour.peut_modifier(request.user, creneau):
        refuser(request, "modification de garde réservée", objet or creneau)


def _engin_poste(creneau, donnees):
    """(engin, poste) d'un poste du créneau, ou (None, None) pour un renfort."""
    if donnees.get("renfort"):
        return None, None
    engin = get_object_or_404(Engin, pk=donnees.get("engin"), cis_id=creneau.planning.cis_id)
    poste = get_object_or_404(PosteArmement, pk=donnees.get("poste"), type_engin_id=engin.type_id)
    return engin, poste


@login_required
def candidats(request, pk):
    """Fragment htmx : agents du centre classés, avec verdict d'éligibilité et alertes pour un poste."""
    creneau = _creneau(request, pk)
    _exiger_modification(request, creneau)
    engin, poste = _engin_poste(creneau, request.GET)
    occupant = AffectationGarde.objects.filter(creneau=creneau, engin=engin, poste=poste).first() if poste else None
    presents = selectors.presences([creneau]).par_creneau.get(creneau.id, set())
    agents = list(
        selectors.agents_du_cis_sur_periode(creneau.planning.cis_id, creneau.debut.date(), creneau.fin.date()).order_by(
            "nom", "prenom"
        )
    )
    verdicts = services.verifier_lot(creneau, poste, agents, occupant.pk if occupant else None)
    lignes = [
        {
            "agent": agent,
            "bloquants": verdicts[agent.id][1],
            "alertes": verdicts[agent.id][2],
            "infos": verdicts[agent.id][0].alertes,
            "present": agent.id in presents,
            "titulaire": bool(occupant and occupant.agent_id == agent.id),
        }
        for agent in agents
    ]
    lignes.sort(key=lambda x: (bool(x["bloquants"]), not x["present"], bool(x["alertes"]), x["agent"].nom))
    return render(
        request,
        "planning/_candidats.html",
        {
            "creneau": creneau,
            "engin": engin,
            "poste": poste,
            "occupant": occupant,
            # P3.3 : en tête les disponibles éligibles ; tous les groupes sont dépliés et chaque agent
            # non affectable porte son motif en clair (demande du 12/12 : « une alerte claire »).
            "groupes": [
                {
                    "titre": "Disponibles et affectables",
                    "aide": "",
                    "lignes": [x for x in lignes if not x["bloquants"] and (x["present"] or x["titulaire"])],
                },
                {
                    "titre": "Affectables, sans disponibilité déclarée",
                    "aide": "à confirmer avec l'agent",
                    "lignes": [x for x in lignes if not x["bloquants"] and not x["present"] and not x["titulaire"]],
                },
                {
                    "titre": "Non affectables",
                    "aide": "le motif est indiqué sous chaque nom",
                    "lignes": [x for x in lignes if x["bloquants"]],
                },
            ],
        },
    )


@login_required
@require_POST
def affecter(request, pk):
    creneau = _creneau(request, pk)
    _exiger_modification(request, creneau)
    engin, poste = _engin_poste(creneau, request.POST)
    agent = get_object_or_404(
        selectors.agents_du_cis_sur_periode(creneau.planning.cis_id, creneau.debut.date(), creneau.fin.date()),
        pk=request.POST.get("agent"),
    )
    occupant = AffectationGarde.objects.filter(creneau=creneau, engin=engin, poste=poste).first() if poste else None
    try:
        garde_du_jour.ajouter(
            creneau, engin, poste, agent, request.user, request.POST.get("justification", ""), remplace=occupant
        )
        messages.success(request, f"{agent} affecté : {f'{engin} — {poste.libelle}' if poste else 'renfort'}.")
    except services.JustificationRequise as erreur:
        messages.warning(request, "Justification obligatoire : " + " ; ".join(erreur.motifs))
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    return redirect(_retour_garde(request, creneau.pk))


@login_required
@require_POST
def retirer(request, pk):
    affectation = get_object_or_404(AffectationGarde.objects.select_related("creneau__planning", "agent"), pk=pk)
    if affectation.creneau.planning.cis_id not in cis_accessibles(request.user):
        refuser(request, "affectation hors périmètre", affectation)
    _exiger_modification(request, affectation.creneau, affectation)
    try:
        garde_du_jour.retirer(affectation, request.user, request.POST.get("motif", ""))
        messages.success(request, f"{affectation.agent} retiré de la garde.")
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    return redirect(_retour_garde(request, affectation.creneau_id))


def _retour_garde(request, creneau_id) -> str:
    """Retour à la feuille du jour quand l'action en vient, sinon à la page du créneau."""
    from django.utils.http import url_has_allowed_host_and_scheme

    retour = request.POST.get("retour", "")
    if retour and url_has_allowed_host_and_scheme(retour, {request.get_host()}, require_https=request.is_secure()):
        return retour
    return reverse("planning:creneau", args=[creneau_id])


@login_required
@require_POST
def indisponible(request, pk):
    """RF-35 : présent mais indisponible (occupé à la caserne ou autre motif), ou de nouveau disponible."""
    affectation = get_object_or_404(AffectationGarde.objects.select_related("creneau__planning", "agent"), pk=pk)
    if affectation.creneau.planning.cis_id not in cis_accessibles(request.user):
        refuser(request, "affectation hors périmètre", affectation)
    if not garde_du_jour.peut_declarer(request.user, affectation.creneau):
        refuser(request, "indisponibilité en garde réservée à la garde du jour", affectation)
    try:
        if request.POST.get("lever"):
            garde_du_jour.lever_indisponibilite(affectation, request.user)
            messages.success(request, f"{affectation.agent} de nouveau disponible.")
        else:
            garde_du_jour.declarer_indisponible(
                affectation, request.user, request.POST.get("motif", ""), request.POST.get("precision", "")
            )
            messages.success(request, f"{affectation.agent} présent mais indisponible.")
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    return redirect(_retour_garde(request, affectation.creneau_id))


# --- Feuille de garde du jour (spec 4.6 : imprimable, consultable hors ligne) -------------------


@login_required
def feuille_du_jour(request):
    cis, centres = _cis(request)
    jour = _jour(request)
    blocs = []
    for c in selectors.creneaux_du_jour(cis.pk, jour):
        if c.planning.etat == Planning.Etat.BROUILLON and not _peut_planifier(request, cis.pk):
            continue
        engins, renforts = selectors.armement(c)
        blocs.append(
            {
                "creneau": c,
                "engins": engins,
                "renforts": renforts,
                # RF-35 : le chef de garde modifie la garde du jour depuis la feuille.
                "modifier": garde_du_jour.peut_modifier(request.user, c) and not services.est_verrouille(c),
                "declarer": garde_du_jour.peut_declarer(request.user, c),
            }
        )
    return render(
        request,
        "planning/feuille_du_jour.html",
        {
            "cis": cis,
            "centres": centres,
            "jour": jour,
            "veille": jour - timedelta(days=1),
            "lendemain": jour + timedelta(days=1),
            "blocs": blocs,
            "edite_le": timezone.now(),
            "aujourd_hui": jour == timezone.localdate(),
            "motifs_indisponibilite": IndisponibiliteGarde.Motif.choices,
        },
    )


@login_required
def previsions(request):
    """Potentiel prévisionnel sur l'horizon du centre : créneaux sous le POJ, postes vacants, carte de chaleur."""
    from . import previsions as prev

    cis, centres = _cis(request, ROLES_PREVISIONS)
    _exiger(request, ROLES_PREVISIONS, cis.pk)
    jours, anticipation = prev.horizon(cis)
    aujourd_hui = timezone.localdate()
    prevision = prev.prevoir(cis, aujourd_hui, jours)
    return render(
        request,
        "planning/previsions.html",
        {
            "cis": cis,
            "centres": centres,
            "prevision": prevision,
            "carte": prevision.carte(),
            "fin": aujourd_hui + timedelta(days=jours - 1),
            "anticipation": anticipation,
            "limite_alerte": aujourd_hui + timedelta(days=anticipation),
            "peut_planifier": _peut_planifier(request, cis.pk),
        },
    )


@login_required
def pdf_planning(request, pk):
    """Export PDF imprimable du planning mensuel (spec 4.6), au format paysage."""
    planning = get_object_or_404(Planning.objects.select_related("cis"), pk=pk)
    if planning.cis_id not in cis_accessibles(request.user):
        refuser(request, "planning hors périmètre", planning)
    if planning.etat == Planning.Etat.BROUILLON and not _peut_planifier(request, planning.cis_id):
        raise Http404
    from weasyprint import HTML

    tz = fuseau()
    jours = []
    jour = planning.mois
    affectations = (
        AffectationGarde.objects.filter(creneau__planning=planning)
        .select_related("creneau__modele", "agent__grade", "engin", "poste")
        .order_by("debut", "engin__ordre", "poste__ordre")
    )
    par_jour: dict[date, list] = {}
    for a in affectations:
        par_jour.setdefault(a.debut.astimezone(tz).date(), []).append(a)
    while jour.month == planning.mois.month:
        jours.append((jour, par_jour.get(jour, [])))
        jour += timedelta(days=1)
    html = render_to_string(
        "planning/pdf_planning.html",
        {"planning": planning, "libelle_mois": libelle_mois(planning.mois), "jours": jours, "edite_le": timezone.now()},
        request=request,
    )
    pdf = HTML(string=html, base_url=request.build_absolute_uri("/")).write_pdf()
    reponse = HttpResponse(pdf, content_type="application/pdf")
    reponse["Content-Disposition"] = f'inline; filename="planning-{planning.cis.code}-{planning.mois:%Y-%m}.pdf"'
    return reponse


# --- Planning individuel et flux ICS (spec 4.6) -------------------------------------------------


@login_required
def mes_gardes(request):
    agent = _agent_connecte(request)
    if agent is None:
        return render(request, "planning/mes_gardes.html", {"agent": None})
    maintenant = timezone.now()
    a_venir = list(selectors.gardes_de_l_agent(agent, maintenant, maintenant + timedelta(days=120)))
    passees = list(selectors.gardes_de_l_agent(agent, maintenant - timedelta(days=60), maintenant))[::-1]
    echanges_en_cours = set(
        Echange.objects.filter(
            affectation__in=a_venir, etat__in=[Echange.Etat.DEMANDE, Echange.Etat.ACCEPTE]
        ).values_list("affectation_id", flat=True)
    )
    from .models import Confirmation

    confirmations = {c.creneau_id: c for c in Confirmation.objects.filter(agent=agent, debut__gt=maintenant)}
    for g in a_venir:
        g.confirmation = confirmations.get(g.creneau_id)
    debut_mois = datetime.combine(timezone.localdate().replace(day=1), datetime.min.time(), tzinfo=fuseau())
    compteur = selectors.compteurs([agent.id], debut_mois, debut_mois + relativedelta(months=1)).get(agent.id)
    jeton = request.session.pop("kp_jeton_ics", None)
    return render(
        request,
        "planning/mes_gardes.html",
        {
            "agent": agent,
            "a_venir": a_venir,
            "prochaine": a_venir[0] if a_venir else None,
            "passees": passees[:10],
            "echanges_en_cours": echanges_en_cours,
            "compteur": compteur,
            "jeton_ics": jeton,
            "url_ics": request.build_absolute_uri(reverse("planning:ics", args=[jeton])) if jeton else None,
            "ics_actif": JetonCalendrier.objects.filter(agent=agent).exists(),
            "libelle_mois": libelle_mois(timezone.localdate().replace(day=1)),
        },
    )


@login_required
@require_POST
def regenerer_ics(request):
    agent = _agent_connecte(request)
    if agent is None:
        refuser(request, "compte sans fiche agent")
    if request.POST.get("action") == "revoquer":
        JetonCalendrier.objects.filter(agent=agent).delete()
        messages.success(request, "Lien d'agenda révoqué : les agendas abonnés ne se mettront plus à jour.")
    else:
        request.session["kp_jeton_ics"] = JetonCalendrier.regenerer(agent)
        messages.success(request, "Nouveau lien d'agenda créé. L'ancien ne fonctionne plus.")
    return redirect("planning:mes_gardes")


def _ics_texte(valeur: str) -> str:
    return valeur.replace("\\", "\\\\").replace(";", r"\;").replace(",", "\\,").replace("\n", "\\n")


def ics(request, jeton):
    """Flux public par URL secrète : n'expose que les gardes publiées de l'agent (spec 4.6)."""
    ligne = (
        JetonCalendrier.objects.filter(empreinte=JetonCalendrier.empreinte_de(jeton)).select_related("agent").first()
    )
    if ligne is None:
        raise Http404
    maintenant = timezone.now()
    gardes = selectors.gardes_de_l_agent(ligne.agent, maintenant - timedelta(days=60), maintenant + timedelta(days=365))
    hote = request.get_host().split(":")[0]
    lignes = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Kazern Pilot//Gardes//FR",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Mes gardes",
    ]
    horodatage = maintenant.strftime("%Y%m%dT%H%M%SZ")
    for g in gardes:
        poste = f"{g.engin} — {g.poste.libelle}" if g.poste else "Renfort"
        lignes += [
            "BEGIN:VEVENT",
            f"UID:garde-{g.pk}@{hote}",
            f"DTSTAMP:{horodatage}",
            f"DTSTART:{g.debut.astimezone(fuseau('UTC')):%Y%m%dT%H%M%SZ}",
            f"DTEND:{g.fin.astimezone(fuseau('UTC')):%Y%m%dT%H%M%SZ}",
            f"SUMMARY:{_ics_texte(g.creneau.modele.libelle + ' — ' + poste)}",
            f"LOCATION:{_ics_texte(g.creneau.planning.cis.nom)}",
            "END:VEVENT",
        ]
    lignes.append("END:VCALENDAR")
    reponse = HttpResponse("\r\n".join(lignes) + "\r\n", content_type="text/calendar; charset=utf-8")
    reponse["Cache-Control"] = "private, max-age=900"
    return reponse


# --- Disponibilités prévisionnelles des SPV (spec 4.2) -------------------------------------------


@login_required
def disponibilites(request):
    agent = _agent_connecte(request)
    if agent is None:
        return render(request, "planning/disponibilites.html", {"agent": None})
    ids = cis_accessibles(request.user) & cis_de_l_agent(agent)
    centres = list(CIS.objects.filter(pk__in=ids).order_by("nom", "pk"))
    voulu = request.GET.get("cis")
    if voulu is not None and voulu not in {str(c.pk) for c in centres}:
        refuser(request, "centre hors affectation ou habilitation en cours")
    if not centres:
        return render(request, "planning/disponibilites.html", {"agent": agent, "centres": []})
    cis = next((c for c in centres if str(c.pk) == str(voulu)), centres[0])
    mois = _mois(request) if request.GET.get("mois") else timezone.localdate().replace(day=1) + relativedelta(months=1)
    nature = request.GET.get("nature") if request.GET.get("nature") in Disponibilite.Nature.values else "garde"
    modeles = list(ModeleCreneau.objects.filter(cis=cis, actif=True))
    du_mois = Disponibilite.objects.filter(
        agent=agent, cis=cis, jour__gte=mois, jour__lt=mois + relativedelta(months=1)
    )
    deja = set(du_mois.filter(modele__isnull=False, nature=nature).values_list("modele_id", "jour"))
    plages = list(du_mois.filter(modele__isnull=True).order_by("debut"))
    regles = regles_planning(cis, mois)
    from kazern.core.feries import est_ferie

    ouverte = services.saisie_ouverte(cis, mois)
    maintenant = timezone.now()
    semaines, jour = [], mois - timedelta(days=mois.weekday())
    while jour < mois + relativedelta(months=1):
        semaine = []
        for _ in range(7):
            semaine.append(
                {
                    "jour": jour,
                    "dans_le_mois": jour.month == mois.month,
                    "ferie": est_ferie(jour, regles.feries_locaux),
                    "creneaux": [
                        _case_dispo(m, jour, (m.pk, jour) in deja, ouverte, maintenant)
                        for m in modeles
                        if m.jours[jour.weekday()] == "1"
                    ],
                }
            )
            jour += timedelta(days=1)
        semaines.append(semaine)
    aujourdhui = _dispos_du_jour(agent, cis, modeles, maintenant)
    limite = services.date_limite_disponibilites(cis, mois)
    # Après la date limite, on peut encore se déclarer disponible pour ce qui n'est pas terminé (12/12).
    tardive = not ouverte and mois + relativedelta(months=1) > timezone.localdate()
    return render(
        request,
        "planning/disponibilites.html",
        {
            "agent": agent,
            "cis": cis,
            "centres": centres,
            "mois": mois,
            "libelle_mois": libelle_mois(mois),
            "precedent": mois - relativedelta(months=1),
            "suivant": mois + relativedelta(months=1),
            "semaines": semaines,
            "jours_courts": JOURS_COURTS,
            "ouverte": ouverte,
            "limite": limite,
            "tardive": tardive,
            "libelle_saisie": f"Saisie ouverte jusqu'au {limite:%d/%m/%Y}"
            if ouverte
            else (
                "Date limite passée : vous pouvez encore vous déclarer disponible"
                if tardive
                else f"Saisie close depuis le {limite:%d/%m/%Y}"
            ),
            "nb": len(deja),
            "modeles": modeles,
            "nature": nature,
            "natures": Disponibilite.Nature.choices,
            "plages": plages,
            "types_plage": services.TYPES_PLAGE,
            "releve": services.heure_releve(cis),
            "aujourdhui": aujourdhui,
            "jour_aujourdhui": timezone.localdate(),
            "jour_min_plage": max(mois, timezone.localdate()),
        },
    )


def _dispos_du_jour(agent, cis, modeles, maintenant) -> list[dict]:
    """Gardes d'hier et d'aujourd'hui pas encore terminées, quel que soit le mois affiché (demande du 12/12).

    Le sapeur se déclare libre « en cas de besoin » sans devoir revenir au mois en cours dans la grille.
    """
    from kazern.core.temps import periode_creneau

    aujourd_hui = timezone.localdate(maintenant)
    jours = (aujourd_hui - timedelta(days=1), aujourd_hui)
    deja = set(
        Disponibilite.objects.filter(
            agent=agent, cis=cis, nature="garde", modele__isnull=False, jour__in=jours
        ).values_list("modele_id", "jour")
    )
    cases = []
    for jour in jours:
        ouverte = services.saisie_ouverte(cis, jour.replace(day=1))
        for modele in modeles:
            if modele.jours[jour.weekday()] != "1":
                continue
            debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
            if fin <= maintenant:
                continue
            case = _case_dispo(modele, jour, (modele.pk, jour) in deja, ouverte, maintenant)
            case.update(jour=jour, debut=debut, fin=fin, en_cours=debut <= maintenant)
            cases.append(case)
    return cases


@login_required
def disponibilites_centre(request):
    """Disponibilités déclarées par les agents du centre (demande du 12/12) : chef de centre, chef de garde, admin."""
    cis, centres = _cis(request, ROLES_PREVISIONS)
    _exiger(request, ROLES_PREVISIONS, cis.pk)
    mois = _mois(request) if request.GET.get("mois") else timezone.localdate().replace(day=1)
    nature = request.GET.get("nature") if request.GET.get("nature") in Disponibilite.Nature.values else "garde"
    jours, agents = selectors.disponibles_du_mois(cis, mois, nature)
    choisi = next((a for a in agents if str(a.pk) == request.GET.get("agent", "")), None)
    if choisi is not None:
        for j in jours:
            j.lignes = [(m, presents) for m, presents in j.lignes if choisi in presents]
        jours = [j for j in jours if j.lignes]
    return render(
        request,
        "planning/disponibilites_centre.html",
        {
            "cis": cis,
            "centres": centres,
            "mois": mois,
            "libelle_mois": libelle_mois(mois),
            "precedent": mois - relativedelta(months=1),
            "suivant": mois + relativedelta(months=1),
            "nature": nature,
            "natures": Disponibilite.Nature.choices,
            "jours": jours,
            "agents": agents,
            "choisi": choisi,
            "aujourd_hui": timezone.localdate(),
        },
    )


def _case_dispo(modele, jour, dispo: bool, ouverte: bool, maintenant) -> dict:
    """Bouton d'un créneau type : modifiable si la saisie est ouverte, ou pour se déclarer sur une garde à venir."""
    from kazern.core.temps import periode_creneau

    _, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
    return {"modele": modele, "dispo": dispo, "modifiable": ouverte or (not dispo and fin > maintenant)}


@login_required
@require_POST
def basculer_disponibilite(request):
    agent = _agent_connecte(request)
    if agent is None:
        refuser(request, "compte sans fiche agent")
    modele = get_object_or_404(ModeleCreneau.objects.select_related("cis"), pk=request.POST.get("modele"))
    if modele.cis_id not in cis_accessibles(request.user) & cis_de_l_agent(agent):
        refuser(request, "centre hors affectation ou habilitation en cours", modele)
    jour = date.fromisoformat(request.POST.get("jour", ""))
    voulu = request.POST.get("dispo") == "1"
    nature = request.POST.get("nature") if request.POST.get("nature") in Disponibilite.Nature.values else "garde"
    erreur = None
    try:
        services.basculer_disponibilite(agent, modele.cis, modele, jour, voulu, nature=nature)
    except services.ErreurPlanning as e:
        erreur = e.motifs[0]
        voulu = not voulu
    if request.headers.get("HX-Request"):
        return render(
            request,
            "planning/_dispo_bouton.html",
            {
                "c": _case_dispo(
                    modele, jour, voulu, services.saisie_ouverte(modele.cis, jour.replace(day=1)), timezone.now()
                ),
                "jour": jour,
                "erreur": erreur,
                "nature": nature,
            },
        )
    if erreur:
        messages.error(request, erreur)
    return redirect(f"{reverse('planning:disponibilites')}?cis={modele.cis_id}&mois={jour:%Y-%m}&nature={nature}")


def _heure(texte):
    try:
        return time.fromisoformat(texte) if texte else None
    except ValueError:
        return None


@login_required
@require_POST
def ajouter_plage(request):
    """Plage de disponibilité de jour, de nuit ou aux heures choisies, en garde postée ou en astreinte (P3.1)."""
    agent = _agent_connecte(request)
    if agent is None:
        refuser(request, "compte sans fiche agent")
    cis = get_object_or_404(CIS, pk=request.POST.get("cis"))
    if cis.pk not in cis_accessibles(request.user) & cis_de_l_agent(agent):
        refuser(request, "centre hors affectation ou habilitation en cours", cis)
    nature = request.POST.get("nature", "garde")
    try:
        jour = date.fromisoformat(request.POST.get("jour", ""))
    except ValueError:
        messages.error(request, "Date invalide.")
        return redirect(f"{reverse('planning:disponibilites')}?cis={cis.pk}")
    try:
        plage = services.ajouter_plage(
            agent,
            cis,
            jour,
            request.POST.get("type", ""),
            nature,
            _heure(request.POST.get("heure_debut")),
            _heure(request.POST.get("heure_fin")),
        )
    except services.ErreurPlanning as e:
        messages.error(request, e.motifs[0])
    else:
        debut, fin = timezone.localtime(plage.debut), timezone.localtime(plage.fin)
        messages.success(
            request,
            f"Disponible en {plage.get_nature_display().lower()} du {debut:%d/%m %H:%M} au {fin:%d/%m %H:%M}.",
        )
    return redirect(f"{reverse('planning:disponibilites')}?cis={cis.pk}&mois={jour:%Y-%m}&nature={nature}")


@login_required
@require_POST
def supprimer_plage(request, pk):
    agent = _agent_connecte(request)
    if agent is None:
        refuser(request, "compte sans fiche agent")
    plage = get_object_or_404(Disponibilite, pk=pk, agent=agent, modele__isnull=True)
    if plage.cis_id not in cis_accessibles(request.user) & cis_de_l_agent(agent):
        refuser(request, "centre hors affectation ou habilitation en cours", plage)
    try:
        services.supprimer_plage(agent, plage.pk)
    except services.ErreurPlanning as e:
        messages.error(request, e.motifs[0])
    else:
        messages.success(request, "Plage retirée.")
    return redirect(
        f"{reverse('planning:disponibilites')}?cis={plage.cis_id}&mois={plage.jour:%Y-%m}&nature={plage.nature}"
    )


@login_required
@require_POST
def copier_semaine(request):
    agent = _agent_connecte(request)
    if agent is None:
        refuser(request, "compte sans fiche agent")
    cis = get_object_or_404(CIS, pk=request.POST.get("cis"))
    if cis.pk not in cis_accessibles(request.user) & cis_de_l_agent(agent):
        refuser(request, "centre hors affectation ou habilitation en cours", cis)
    lundi = date.fromisoformat(request.POST.get("lundi", ""))
    try:
        n = services.copier_semaine(agent, cis, lundi)
        messages.success(request, f"Semaine du {lundi:%d/%m} recopiée sur le reste du mois ({n} créneaux).")
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    mois = (lundi + timedelta(days=6)).replace(day=1)
    return redirect(f"{reverse('planning:disponibilites')}?cis={cis.pk}&mois={mois:%Y-%m}")


# --- Échanges et remplacements (spec 4.5) -----------------------------------------------------


@login_required
def echanges(request):
    agent = _agent_connecte(request)
    cis_valides = cis_accessibles(request.user, ROLES_VALIDATION_ECHANGE)
    base = Echange.objects.select_related(
        "affectation__creneau__modele",
        "affectation__creneau__planning__cis",
        "affectation__engin",
        "affectation__poste",
        "demandeur",
        "remplacant",
    )
    contexte = {
        "agent": agent,
        "a_repondre": base.filter(remplacant=agent, etat=Echange.Etat.DEMANDE) if agent else [],
        "mes_demandes": base.filter(demandeur=agent).order_by("-cree_le")[:20] if agent else [],
        "a_valider": base.filter(etat=Echange.Etat.ACCEPTE, affectation__creneau__planning__cis_id__in=cis_valides),
        "historique": base.filter(affectation__creneau__planning__cis_id__in=cis_valides).exclude(
            etat__in=[Echange.Etat.DEMANDE, Echange.Etat.ACCEPTE]
        )[:20],
        "valideur": bool(cis_valides),
    }
    return render(request, "planning/echanges.html", contexte)


@login_required
def demander_echange(request, pk):
    agent = _agent_connecte(request)
    affectation = get_object_or_404(
        AffectationGarde.objects.select_related("creneau__modele", "creneau__planning__cis", "engin", "poste"), pk=pk
    )
    if agent is None or affectation.agent_id != agent.pk:
        refuser(request, "garde d'un autre agent", affectation)
    agents = (
        selectors.agents_du_cis_sur_periode(
            affectation.creneau.planning.cis_id, affectation.debut.date(), affectation.fin.date()
        )
        .exclude(pk=agent.pk)
        .order_by("nom", "prenom")
    )
    formulaire = forms.FormulaireEchange(request.POST or None, agents=agents)
    if request.method == "POST" and formulaire.is_valid():
        try:
            services.demander_echange(
                affectation, agent, formulaire.cleaned_data["remplacant"], formulaire.cleaned_data["motif"]
            )
            messages.success(request, "Demande envoyée. Votre remplaçant doit l'accepter, puis le chef la valider.")
            return redirect("planning:echanges")
        except services.ErreurPlanning as erreur:
            for motif in erreur.motifs:
                formulaire.add_error("remplacant", motif)
    return render(request, "planning/demander_echange.html", {"affectation": affectation, "formulaire": formulaire})


@login_required
@require_POST
def repondre_echange(request, pk):
    echange = get_object_or_404(Echange, pk=pk)
    agent = _agent_connecte(request)
    try:
        services.repondre_echange(echange, agent, request.POST.get("reponse") == "oui")
        messages.success(request, "Réponse enregistrée.")
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    from kazern.core.vues import rediriger_suivant

    return rediriger_suivant(request, "planning:echanges")


@login_required
@require_POST
def valider_echange(request, pk):
    echange = get_object_or_404(Echange.objects.select_related("affectation__creneau__planning"), pk=pk)
    _exiger(request, ROLES_VALIDATION_ECHANGE, echange.affectation.creneau.planning.cis_id, echange)
    try:
        services.valider_echange(
            echange,
            request.user,
            request.POST.get("decision") == "valider",
            request.POST.get("commentaire", ""),
            request.POST.get("justification", ""),
        )
        messages.success(request, "Décision enregistrée, agents prévenus.")
    except services.JustificationRequise as erreur:
        messages.warning(request, "Justification obligatoire : " + " ; ".join(erreur.motifs))
    except services.ErreurPlanning as erreur:
        _erreurs(request, erreur)
    from kazern.core.vues import rediriger_suivant

    return rediriger_suivant(request, "planning:echanges")


# --- Compteurs (spec 4.7) ----------------------------------------------------------------------


PERIODES = {"mois": "Mois en cours", "30": "30 derniers jours", "90": "90 derniers jours", "365": "12 derniers mois"}


@login_required
def compteurs(request):
    cis, centres = _cis(request, ROLES_VALIDATION_ECHANGE)
    _exiger(request, ROLES_VALIDATION_ECHANGE, cis.pk)
    periode = request.GET.get("periode", "mois")
    if periode not in PERIODES:
        periode = "mois"
    tz = fuseau()
    aujourd_hui = timezone.localdate()
    if periode == "mois":
        debut_jour = aujourd_hui.replace(day=1)
        fin_jour = debut_jour + relativedelta(months=1)
    else:
        fin_jour = aujourd_hui + timedelta(days=1)
        debut_jour = fin_jour - timedelta(days=int(periode))
    debut = datetime.combine(debut_jour, datetime.min.time(), tzinfo=tz)
    fin = datetime.combine(fin_jour, datetime.min.time(), tzinfo=tz)
    agents = list(selectors.agents_du_cis_sur_periode(cis.pk, debut_jour, fin_jour).order_by("nom", "prenom"))
    regles = regles_planning(cis, aujourd_hui)
    valeurs = selectors.compteurs([a.id for a in agents], debut, fin, regles.feries_locaux)
    lignes = [(a, valeurs[a.id]) for a in agents]
    maxi = max((c.heures_total for _, c in lignes), default=0) or 1
    moyenne = sum(c.nuits + c.week_ends + c.feries for _, c in lignes) / len(lignes) if lignes else 0
    return render(
        request,
        "planning/compteurs.html",
        {
            "cis": cis,
            "centres": centres,
            "periode": periode,
            "periodes": PERIODES,
            "lignes": lignes,
            "maxi": maxi,
            "moyenne_penibilite": moyenne,
            "seuil_equite": moyenne + regles.ecart_equite,
            "debut": debut_jour,
            "fin": fin_jour - timedelta(days=1),
        },
    )


# --- Paramétrage du centre (spec 4.1) ---------------------------------------------------------


@login_required
def parametrage(request):
    cis, centres = _cis(request, ROLES_PLANIFICATION)
    _exiger(request, ROLES_PLANIFICATION, cis.pk)
    sdis = cis.groupement.sdis
    agents = selectors.agents_du_cis_sur_periode(cis.pk, timezone.localdate(), timezone.localdate()).order_by("nom")
    objet = request.POST.get("objet") or request.GET.get("objet")
    instance_pk = request.POST.get("pk") or request.GET.get("pk")
    classes = {
        "modele": (forms.FormulaireModeleCreneau, ModeleCreneau, {}),
        "engin": (forms.FormulaireEngin, Engin, {"sdis": sdis}),
        "equipe": (forms.FormulaireEquipe, Equipe, {"agents": agents}),
        "cycle": (forms.FormulaireCycle, Cycle, {"cis": cis}),
    }
    formulaires = {}
    for cle, (classe, modele, options) in classes.items():
        instance = modele.objects.filter(pk=instance_pk, cis=cis).first() if objet == cle and instance_pk else None
        donnees = request.POST if request.method == "POST" and objet == cle else None
        formulaires[cle] = classe(donnees, instance=instance, prefix=cle, **options)
    if request.method == "POST" and objet in formulaires:
        formulaire = formulaires[objet]
        if formulaire.is_valid():
            if objet != "cycle":
                formulaire.instance.cis = cis
            formulaire.save()
            messages.success(request, "Paramétrage enregistré.")
            return redirect(f"{reverse('planning:parametrage')}?cis={cis.pk}#{objet}")
    return render(
        request,
        "planning/parametrage.html",
        {
            "cis": cis,
            "centres": centres,
            "modeles": ModeleCreneau.objects.filter(cis=cis),
            "engins": Engin.objects.filter(cis=cis)
            .select_related("type")
            .prefetch_related("type__postes__competences"),
            "equipes": Equipe.objects.filter(cis=cis).prefetch_related("membres"),
            "cycles": Cycle.objects.filter(cis=cis).select_related("modele"),
            "noms_equipes": dict(Equipe.objects.filter(cis=cis).values_list("id", "nom")),
            "formulaires": formulaires,
            "objet_ouvert": objet if request.method == "POST" or instance_pk else None,
        },
    )
