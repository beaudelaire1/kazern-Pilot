"""Écrans RH du centre : tableau de bord, visites, formations, habillement, dossiers, rapports.

Chaque vue vérifie le rôle sur le centre et que l'agent visé en fait partie ; les refus sont
journalisés (kazern.core.vues.refuser). Pilote sur un seul centre : pas de sélecteur affiché.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role
from kazern.core.vues import choisir_cis, refuser
from kazern.personnel import selectors
from kazern.personnel import services as personnel
from kazern.personnel.forms import FormulaireAptitude, FormulaireDocument
from kazern.personnel.models import Agent

from . import aptitude, dossier, formations, habillement, rapports, tableau, visites
from .droits import ROLES_APTITUDE, ROLES_FORMATIONS, ROLES_MODULE, ROLES_RH, ROLES_VISITES
from .forms import (
    FormulaireDemande,
    FormulaireInscription,
    FormulaireMouvement,
    FormulaireRecuperation,
    FormulaireSession,
    FormulaireTailles,
    FormulaireVisite,
)
from .models import (
    DemandeTenue,
    DetentionTenue,
    MouvementTenue,
    SessionFormation,
    StockTenue,
    TaillesAgent,
    VisiteMedicale,
)

Action = EvenementAudit.Action


# --- Briques ----------------------------------------------------------------------------------------


def _centre(request, roles):
    if not a_role(request.user, roles):
        refuser(request, "module RH réservé")
    cis, _ = choisir_cis(request, roles)
    return cis


def _onglets(request, cis) -> dict:
    return {
        "rh": a_role(request.user, ROLES_RH, cis.pk),
        "visites": a_role(request.user, ROLES_VISITES, cis.pk),
        "formations": a_role(request.user, ROLES_FORMATIONS, cis.pk),
        "aptitude": a_role(request.user, ROLES_APTITUDE, cis.pk),
    }


def _page(request, gabarit, cis, **contexte):
    return render(request, gabarit, {"cis": cis, "onglets": _onglets(request, cis), **contexte})


def _agent_du_centre(request, uid, cis, roles) -> Agent:
    agent = get_object_or_404(Agent.objects.select_related("grade", "utilisateur"), uid=uid)
    if cis.pk not in selectors.cis_de_l_agent(agent) or not a_role(request.user, roles, cis.pk):
        refuser(request, "agent hors du centre", agent)
    return agent


def _erreurs(erreur: ValidationError) -> str:
    return " ".join(erreur.messages)


# --- Tableau de bord --------------------------------------------------------------------------------


@login_required
def tableau_de_bord(request):
    cis = _centre(request, ROLES_MODULE)
    if not a_role(request.user, ROLES_RH, cis.pk):
        # Référents : directement leur écran.
        if a_role(request.user, ROLES_APTITUDE, cis.pk):
            return redirect("rh:aptitude")
        return redirect("rh:visites" if a_role(request.user, ROLES_VISITES, cis.pk) else "rh:formations")
    return _page(request, "rh/tableau.html", cis, s=tableau.synthese(cis))


# --- Visites médicales ------------------------------------------------------------------------------

FILTRES_VISITES = {
    "a_traiter": ("À traiter (60 jours)", (visites.ECHUE, visites.SOUS_30, visites.SOUS_60)),
    "echues": ("Échues", (visites.ECHUE,)),
    "30": ("Dans les 30 jours", (visites.ECHUE, visites.SOUS_30)),
    "toutes": ("Tous les agents", (visites.ECHUE, visites.SOUS_30, visites.SOUS_60, visites.A_JOUR)),
}


@login_required
def liste_visites(request):
    cis = _centre(request, ROLES_VISITES)
    filtre = request.GET.get("vue") if request.GET.get("vue") in FILTRES_VISITES else "a_traiter"
    suivi = visites.suivi(tableau.agents_du_centre(cis))
    compteurs = {
        c: sum(1 for s in suivi if s.categorie == c) for c in (visites.ECHUE, visites.SOUS_30, visites.SOUS_60)
    }
    return _page(
        request,
        "rh/visites.html",
        cis,
        lignes=[s for s in suivi if s.categorie in FILTRES_VISITES[filtre][1]],
        filtre=filtre,
        filtres=[(cle, libelle) for cle, (libelle, _) in FILTRES_VISITES.items()],
        compteurs=compteurs,
        planifiees=VisiteMedicale.objects.filter(cis=cis, etat=VisiteMedicale.Etat.PLANIFIEE)
        .select_related("agent", "convocation")
        .order_by("rendez_vous"),
        peut_planifier=a_role(request.user, ROLES_RH, cis.pk),
    )


@login_required
def planifier_visite(request, uid):
    cis = _centre(request, ROLES_RH)
    agent = _agent_du_centre(request, uid, cis, ROLES_RH)
    visite = VisiteMedicale(agent=agent, cis=cis, rendez_vous=visites.rendez_vous_par_defaut())
    formulaire = FormulaireVisite(request.POST or None, instance=visite)
    if request.method == "POST" and formulaire.is_valid():
        try:
            visite = visites.planifier(formulaire.save(commit=False), request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, "Rendez-vous enregistré. Générez la convocation pour l'agent.")
            return redirect("rh:visite", uid=visite.uid)
    return _page(
        request,
        "rh/formulaire.html",
        cis,
        formulaire=formulaire,
        titre=f"Visite médicale — {agent}",
        retour=reverse("rh:visites"),
    )


def _visite(request, uid, roles):
    visite = get_object_or_404(VisiteMedicale.objects.select_related("agent", "cis", "convocation"), uid=uid)
    if not a_role(request.user, roles, visite.cis_id):
        refuser(request, "visite hors périmètre", visite)
    return visite


@login_required
def visite(request, uid):
    visite = _visite(request, uid, ROLES_VISITES)
    referent = a_role(request.user, [Role.REFERENT_APTITUDE], visite.cis_id)
    formulaire = (
        FormulaireAptitude(request.POST or None, initial={"decide_le": timezone.localdate()})
        if referent and visite.etat == VisiteMedicale.Etat.PLANIFIEE
        else None
    )
    if request.method == "POST" and formulaire is not None and formulaire.is_valid():
        try:
            visites.enregistrer_resultat(visite, request.user, **formulaire.cleaned_data)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        except PermissionError:
            refuser(request, "saisie d'aptitude réservée", visite)
        else:
            messages.success(request, "Résultat enregistré : la visite est close.")
            return redirect("rh:visite", uid=visite.uid)
    aptitude = visite.aptitude
    return _page(
        request,
        "rh/visite.html",
        visite.cis,
        visite=visite,
        gestion=a_role(request.user, ROLES_RH, visite.cis_id),
        formulaire=formulaire,
        # Décision et dates seulement : les fonctions interdites restent au référent.
        decision=aptitude.libelle_statut if aptitude else "",
        aptitude=aptitude,
    )


@login_required
@require_POST
def action_visite(request, uid, action):
    visite = _visite(request, uid, ROLES_RH)
    try:
        if action == "convocation":
            document = visites.generer_convocation(visite, request.user)
            messages.success(request, "Convocation préparée : relisez-la puis diffusez-la à l'agent.")
            return redirect("documents:document", uid=document.uid)
        if action in (VisiteMedicale.Etat.ANNULEE, VisiteMedicale.Etat.NON_PRESENTE):
            visites.changer_etat(visite, action, request.user)
            messages.success(request, "Visite mise à jour.")
        else:
            raise Http404
    except ValidationError as erreur:
        messages.error(request, _erreurs(erreur))
    except PermissionError:
        refuser(request, "convocation réservée", visite)
    return redirect("rh:visite", uid=visite.uid)


# --- Aptitude (référent SSSM, P8) -----------------------------------------------------------------


@login_required
def tableau_aptitude(request):
    """Le détail médical (restrictions, inaptitudes, historique) : référent aptitude seulement, consultation journalisée."""
    cis = _centre(request, ROLES_APTITUDE)
    if not a_role(request.user, ROLES_APTITUDE, cis.pk):
        refuser(request, "tableau aptitude réservé au référent SSSM", cis)
    agents = tableau.agents_du_centre(cis)
    donnees = aptitude.synthese(cis, agents)
    journaliser(Action.CONSULTATION, acteur=request.user, objet=cis, apres={"ecran": "aptitude", "agents": len(agents)})
    return _page(
        request, "rh/aptitude.html", cis, aptitude=donnees, graphiques=[donnees.repartition, donnees.echeances]
    )


# --- Formations -------------------------------------------------------------------------------------


@login_required
def liste_formations(request):
    cis = _centre(request, ROLES_FORMATIONS)
    maintenant = timezone.now()
    return _page(
        request,
        "rh/formations.html",
        cis,
        sessions=SessionFormation.objects.filter(cis=cis, etat=SessionFormation.Etat.PREVUE)
        .select_related("competence")
        .prefetch_related("inscriptions")
        .order_by("debut"),
        passees=SessionFormation.objects.filter(cis=cis, debut__lt=maintenant)
        .exclude(etat=SessionFormation.Etat.PREVUE)
        .select_related("competence")
        .order_by("-debut")[:10],
        incomplets=formations.incomplets(tableau.agents_du_centre(cis), cis),
    )


@login_required
def edition_session(request, uid=None):
    cis = _centre(request, ROLES_FORMATIONS)
    session = get_object_or_404(SessionFormation, uid=uid, cis=cis) if uid else SessionFormation(cis=cis)
    formulaire = FormulaireSession(request.POST or None, instance=session, sdis=cis.groupement.sdis)
    if request.method == "POST" and formulaire.is_valid():
        try:
            session = formations.enregistrer_session(formulaire.save(commit=False), request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, "Session enregistrée.")
            return redirect("rh:session", uid=session.uid)
    return _page(
        request,
        "rh/formulaire.html",
        cis,
        formulaire=formulaire,
        titre="Modifier la session" if uid else "Nouvelle session de formation",
        retour=reverse("rh:formations"),
    )


@login_required
def session(request, uid):
    cis = _centre(request, ROLES_FORMATIONS)
    session = get_object_or_404(SessionFormation.objects.select_related("competence"), uid=uid, cis=cis)
    agents = tableau.agents_du_centre(cis)
    inscrits = set(session.inscriptions.values_list("agent_id", flat=True))
    disponibles = [a for a in agents if a.id not in inscrits]
    formulaire = FormulaireInscription(request.POST or None, agents=disponibles)
    if request.method == "POST" and formulaire.is_valid():
        choisis = [a for a in disponibles if str(a.pk) in formulaire.cleaned_data["agents"]]
        try:
            bilan = formations.inscrire(session, choisis, request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            attente = f", {bilan['attente']} en liste d'attente" if bilan["attente"] else ""
            messages.success(request, f"{bilan['inscrits']} agent(s) inscrit(s) et convoqué(s){attente}.")
            return redirect("rh:session", uid=session.uid)
    inscriptions = list(session.inscriptions.select_related("agent__grade"))
    seances = list(session.seances.all())
    pointages = {
        (e.seance_id, e.inscription_id): e.present
        for e in formations.Emargement.objects.filter(seance__session=session)
    }
    maintenant = timezone.now()
    return _page(
        request,
        "rh/session.html",
        cis,
        session=session,
        inscriptions=[i for i in inscriptions if i.presence != formations.Presence.ATTENTE],
        attente=sorted(
            (i for i in inscriptions if i.presence == formations.Presence.ATTENTE), key=lambda i: (i.inscrit_le, i.pk)
        ),
        seances=[
            {
                "seance": s,
                "passee": s.debut <= maintenant,
                "pointee": any(k[0] == s.pk for k in pointages),
                "presents": sum(1 for k, v in pointages.items() if k[0] == s.pk and v),
            }
            for s in seances
        ],
        presents_proposes=formations.presents_proposes(session),
        jours_soirs=", ".join(
            j
            for j, c in zip(("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."), session.jours, strict=False)
            if c == "1"
        ),
        formulaire=formulaire if session.etat == SessionFormation.Etat.PREVUE else None,
        concernes=formations.concernes(session, disponibles) if session.etat == SessionFormation.Etat.PREVUE else [],
    )


@login_required
@require_POST
def action_session(request, uid, action):
    cis = _centre(request, ROLES_FORMATIONS)
    session = get_object_or_404(SessionFormation, uid=uid, cis=cis)
    try:
        if action == "cloturer":
            presents = {int(x) for x in request.POST.getlist("presents") if x.isdigit()}
            bilan = formations.cloturer(session, presents, request.user)
            messages.success(
                request,
                f"Session close : {bilan['presents']} présent(s), {bilan['absents']} absent(s), "
                f"{bilan['reportes']} compétence(s) mise(s) à jour.",
            )
        elif action == "emarger":
            seance = get_object_or_404(formations.SeanceFormation, pk=request.POST.get("seance"), session=session)
            presents = {int(x) for x in request.POST.getlist("presents") if x.isdigit()}
            nombre = formations.emarger(seance, presents, request.user)
            messages.success(
                request,
                f"Émargement du {timezone.localtime(seance.debut):%d/%m à %H:%M} : {len(presents)} présent(s) sur {nombre}.",
            )
            return redirect(reverse("rh:emargement", args=[session.uid, seance.pk]))
        elif action == "annuler":
            formations.annuler(session, request.user)
            messages.success(request, "Session annulée.")
        elif action == "desinscrire":
            agent = get_object_or_404(Agent, pk=request.POST.get("agent"))
            formations.desinscrire(session, agent, request.user)
            messages.success(request, f"{agent} désinscrit.")
        else:
            raise Http404
    except ValidationError as erreur:
        messages.error(request, _erreurs(erreur))
    return redirect("rh:session", uid=session.uid)


# --- Habillement ------------------------------------------------------------------------------------


@login_required
def etat_habillement(request):
    cis = _centre(request, ROLES_RH)
    etats = habillement.etats(tableau.agents_du_centre(cis), cis.groupement.sdis)
    return _page(
        request,
        "rh/habillement.html",
        cis,
        etats=etats,
        incomplets=sum(1 for e in etats if not e.complet),
        en_attente=DemandeTenue.objects.filter(cis=cis, etat__in=habillement.EN_ATTENTE).count(),
    )


@login_required
def stock(request):
    cis = _centre(request, ROLES_RH)
    formulaire = FormulaireMouvement(request.POST or None, sdis=cis.groupement.sdis)
    if request.method == "POST" and formulaire.is_valid():
        d = formulaire.cleaned_data
        try:
            habillement.mouvement(
                cis,
                d["article"],
                d["taille"],
                formulaire.quantite_signee(),
                d["nature"],
                request.user,
                commentaire=d["commentaire"],
            )
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, "Mouvement enregistré.")
            return redirect("rh:stock")
    return _page(
        request,
        "rh/stock.html",
        cis,
        stocks=StockTenue.objects.filter(cis=cis).select_related("article").order_by("article__libelle", "taille"),
        mouvements=MouvementTenue.objects.filter(cis=cis).select_related("article", "agent", "par")[:30],
        formulaire=formulaire,
    )


@login_required
def demandes(request):
    cis = _centre(request, ROLES_RH)
    toutes = request.GET.get("toutes") == "1"
    qs = DemandeTenue.objects.filter(cis=cis).select_related("agent", "article")
    if not toutes:
        qs = qs.filter(etat__in=(*habillement.EN_ATTENTE, DemandeTenue.Etat.DISTRIBUEE))
    return _page(request, "rh/demandes.html", cis, demandes=qs.order_by("etat", "cree_le"), toutes=toutes)


def _demande(request, uid):
    demande = get_object_or_404(DemandeTenue.objects.select_related("agent", "article", "cis"), uid=uid)
    gestion = a_role(request.user, ROLES_RH, demande.cis_id)
    if not (gestion or demande.agent.utilisateur_id == request.user.id):
        refuser(request, "demande hors périmètre", demande)
    return demande, gestion


@login_required
def demande(request, uid):
    demande, gestion = _demande(request, uid)
    return _page(
        request,
        "rh/demande.html",
        demande.cis,
        demande=demande,
        gestion=gestion,
        etapes=demande.etapes.select_related("par"),
        actions=habillement.actions_possibles(demande) if gestion else [],
        recuperation=FormulaireRecuperation(initial={"taille_rendue": demande.taille}),
    )


@login_required
@require_POST
def avancer_demande(request, uid):
    demande, gestion = _demande(request, uid)
    if not gestion:
        refuser(request, "suivi des demandes réservé", demande)
    cible = request.POST.get("etat", "")
    options = {}
    if cible == DemandeTenue.Etat.RECUPEREE:
        recuperation = FormulaireRecuperation(request.POST)
        recuperation.is_valid()
        options = recuperation.cleaned_data
    else:
        options["commentaire"] = request.POST.get("commentaire", "")[:250]
    try:
        habillement.avancer(demande, cible, request.user, **options)
        messages.success(request, f"Demande : {DemandeTenue.Etat(cible).label.lower()}.")
    except (ValidationError, ValueError) as erreur:
        messages.error(request, _erreurs(erreur) if isinstance(erreur, ValidationError) else "Étape inconnue.")
    return redirect("rh:demande", uid=demande.uid)


def _formulaire_demande(request, agent, cis):
    tailles = TaillesAgent.objects.filter(agent=agent).first()
    formulaire = FormulaireDemande(request.POST or None, sdis=cis.groupement.sdis, tailles=tailles)
    if request.method == "POST" and formulaire.is_valid():
        demande = formulaire.save(commit=False)
        demande.agent, demande.cis, demande.taille = agent, cis, formulaire.cleaned_data["taille"]
        try:
            return formulaire, habillement.demander(demande, request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
    return formulaire, None


@login_required
def demande_pour(request, uid):
    cis = _centre(request, ROLES_RH)
    agent = _agent_du_centre(request, uid, cis, ROLES_RH)
    formulaire, demande = _formulaire_demande(request, agent, cis)
    if demande:
        messages.success(request, "Demande enregistrée.")
        return redirect("rh:demande", uid=demande.uid)
    return _page(
        request,
        "rh/formulaire.html",
        cis,
        formulaire=formulaire,
        titre=f"Demande de tenue — {agent}",
        retour=reverse("rh:habillement"),
    )


@login_required
def tailles(request, uid):
    agent = get_object_or_404(Agent, uid=uid)
    soi = agent.utilisateur_id == request.user.id
    if not (soi or selectors.peut_gerer(request.user, agent)):
        refuser(request, "tailles non modifiables", agent)
    instance = TaillesAgent.objects.filter(agent=agent).first() or TaillesAgent(agent=agent)
    formulaire = FormulaireTailles(request.POST or None, instance=instance)
    if request.method == "POST" and formulaire.is_valid():
        habillement.enregistrer_tailles(formulaire.save(commit=False), request.user)
        messages.success(request, "Tailles enregistrées.")
        if soi and request.POST.get("retour") == "mes_tenues":
            return redirect("rh:mes_tenues")
        return redirect("personnel:fiche", uid=agent.uid)
    return render(
        request,
        "rh/tailles.html",
        {"agent": agent, "formulaire": formulaire, "retour": request.GET.get("retour", ""), "soi": soi},
    )


# --- Espace du sapeur : ses tenues, son dossier -----------------------------------------------------


def _mon_agent(request) -> Agent:
    agent = Agent.objects.filter(utilisateur=request.user).select_related("grade").first()
    if agent is None:
        refuser(request, "aucune fiche agent liée à ce compte")
    return agent


@login_required
def mes_tenues(request):
    agent = _mon_agent(request)
    centres = selectors.cis_de_l_agent(agent)
    from kazern.organisation.models import CIS

    cis = CIS.objects.filter(pk__in=centres).select_related("groupement__sdis").first()
    if cis is None:
        refuser(request, "aucune affectation en cours")
    formulaire, demande = _formulaire_demande(request, agent, cis)
    if demande:
        messages.success(request, "Demande envoyée au gestionnaire.")
        return redirect("rh:mes_tenues")
    etat = habillement.etats([agent], cis.groupement.sdis)[0]
    return render(
        request,
        "rh/mes_tenues.html",
        {
            "agent": agent,
            "etat": etat,
            "tailles": TaillesAgent.objects.filter(agent=agent).first(),
            "detentions": DetentionTenue.objects.filter(agent=agent, quantite__gt=0).select_related("article"),
            "demandes": agent.demandes_tenue.select_related("article")[:20],
            "formulaire": formulaire,
        },
    )


@login_required
def liste_dossiers(request):
    cis = _centre(request, ROLES_RH)
    agents = tableau.agents_du_centre(cis)
    expires = {}
    for document in dossier.documents_expires(agents):
        expires[document.agent_id] = expires.get(document.agent_id, 0) + 1
    from django.db.models import Count

    nombres = dict(
        Agent.objects.filter(pk__in=[a.pk for a in agents]).annotate(n=Count("documents")).values_list("pk", "n")
    )
    lignes = [{"agent": a, "pieces": nombres.get(a.pk, 0), "expires": expires.get(a.pk, 0)} for a in agents]
    return _page(request, "rh/dossiers.html", cis, lignes=lignes)


def _afficher_dossier(request, agent, *, gestion: bool):
    dossier.journaliser_consultation(request.user, agent)
    formulaire = FormulaireDocument() if gestion else None
    return render(
        request,
        "rh/dossier.html",
        {
            "agent": agent,
            "sections": dossier.classer(agent),
            "gestion": gestion,
            "formulaire": formulaire,
            "affectations": agent.affectations.select_related("cis"),
            "grades": agent.historique_grades.select_related("grade"),
            "engagements": agent.engagements.all(),
            "est_moi": agent.utilisateur_id == request.user.id,
        },
    )


@login_required
def dossier_agent(request, uid):
    agent = get_object_or_404(Agent.objects.select_related("grade", "utilisateur"), uid=uid)
    if not dossier.peut_consulter(request.user, agent):
        refuser(request, "dossier hors de vos droits", agent)
    return _afficher_dossier(request, agent, gestion=selectors.peut_gerer(request.user, agent))


@login_required
def mon_dossier(request):
    return _afficher_dossier(request, _mon_agent(request), gestion=False)


@login_required
@require_POST
def deposer_piece(request, uid):
    agent = get_object_or_404(Agent, uid=uid)
    if not selectors.peut_gerer(request.user, agent):
        refuser(request, "dépôt réservé aux RH et au chef de centre", agent)
    formulaire = FormulaireDocument(request.POST, request.FILES)
    if formulaire.is_valid():
        donnees = formulaire.cleaned_data
        try:
            personnel.deposer_document(agent, request.user, donnees.pop("fichier"), **donnees)
            messages.success(request, "Pièce déposée et chiffrée.")
        except ValidationError as erreur:
            messages.error(request, _erreurs(erreur))
    else:
        messages.error(
            request, "Pièce non déposée : " + " ".join(e for errs in formulaire.errors.values() for e in errs)
        )
    return redirect("rh:dossier", uid=agent.uid)


# --- Rapports ---------------------------------------------------------------------------------------


@login_required
def liste_rapports(request):
    cis = _centre(request, ROLES_RH)
    return _page(request, "rh/rapports.html", cis, rapports=rapports.RAPPORTS.values())


@login_required
def rapport(request, cle, format):
    from kazern.echanges import classeurs

    cis = _centre(request, ROLES_RH)
    definition = rapports.RAPPORTS.get(cle)
    if definition is None or format not in ("xlsx", "pdf"):
        raise Http404
    entetes, lignes = definition.produire([cis.pk], cis.groupement.sdis, timezone.localdate().replace(day=1))
    journaliser(Action.EXPORT, acteur=request.user, apres={"rapport_rh": cle, "format": format, "lignes": len(lignes)})
    nom = f"kazern-rh-{cle}-{timezone.localdate():%Y-%m-%d}"
    if format == "xlsx":
        reponse = HttpResponse(
            classeurs.ecrire(definition.titre, entetes, lignes),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        reponse["Content-Disposition"] = f'attachment; filename="{nom}.xlsx"'
        return reponse
    from weasyprint import HTML

    from kazern.documents.services import charte_de

    html = render_to_string(
        "rh/rapport_pdf.html",
        {
            "rapport": definition,
            "entetes": entetes,
            "lignes": lignes,
            "cis": cis,
            "charte": charte_de(cis),
            "edite_le": timezone.now(),
        },
        request=request,
    )
    reponse = HttpResponse(HTML(string=html).write_pdf(), content_type="application/pdf")
    reponse["Content-Disposition"] = f'inline; filename="{nom}.pdf"'
    return reponse


@login_required
def emargement(request, uid, seance):
    """Feuille d'émargement d'une séance : chaque inscrit présent ou absent."""
    cis = _centre(request, ROLES_FORMATIONS)
    session = get_object_or_404(SessionFormation, uid=uid, cis=cis)
    seance = get_object_or_404(formations.SeanceFormation, pk=seance, session=session)
    inscriptions = session.inscriptions.filter(presence=formations.Presence.INSCRIT).select_related("agent__grade")
    pointes = dict(seance.emargements.values_list("inscription_id", "present"))
    return _page(
        request,
        "rh/emargement.html",
        cis,
        session=session,
        seance=seance,
        lignes=[(i, pointes.get(i.pk)) for i in inscriptions],
        pointee=bool(pointes),
        commencee=seance.debut <= timezone.now(),
    )


@login_required
def calendrier_formations(request):
    """Calendrier annuel des formations du centre : consultable par tout le personnel, géré par le référent."""
    from kazern.comptes.perimetre import cis_accessibles
    from kazern.organisation.models import CIS

    ids = set(cis_accessibles(request.user))
    agent = getattr(request.user, "agent", None)
    if agent is not None:
        ids |= set(agent.affectations.values_list("cis_id", flat=True))
    centres = list(CIS.objects.filter(pk__in=ids).order_by("nom"))
    if not centres:
        refuser(request, "aucun centre dans le périmètre")
    cis = next((c for c in centres if str(c.pk) == request.GET.get("cis")), centres[0])
    aujourd_hui = timezone.localdate()
    try:
        annee = int(request.GET.get("annee", aujourd_hui.year))
    except ValueError:
        annee = aujourd_hui.year
    annee = min(max(annee, 2000), 2100)
    gestion = a_role(request.user, ROLES_FORMATIONS, cis.pk)
    mes_sessions = set()
    if agent is not None:
        mes_sessions = set(
            agent.inscriptions_formation.exclude(presence=formations.Presence.ATTENTE).values_list(
                "session_id", flat=True
            )
        )
    return render(
        request,
        "rh/calendrier_formations.html",
        {
            "cis": cis,
            "annee": annee,
            "precedente": annee - 1,
            "suivante": annee + 1,
            "mois": formations.calendrier_annuel(cis, annee),
            "gestion": gestion,
            "mes_sessions": mes_sessions,
            "aujourd_hui": aujourd_hui,
            "onglets": _onglets(request, cis) if gestion else None,
        },
    )
