from django import forms as django_forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.competences.eligibilite import LIBELLES_ETATS, etat_competence
from kazern.competences.forms import FormulaireCompetenceAgent, FormulaireSeance
from kazern.competences.models import Competence
from kazern.competences.selectors import charger_contextes, charger_regles
from kazern.comptes.models import Habilitation, Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.comptes.services import inviter
from kazern.core.vues import refuser
from kazern.organisation.models import CIS
from kazern.organisation.selectors import cis_du_perimetre, sdis_de_l_instance

from . import corrections, espace, forms, photos, selectors, services
from .models import AffectationCIS, Agent, DemandeRectification, Document, Statut


def _agent(request, uid, roles=None) -> Agent:
    agent = get_object_or_404(Agent.objects.select_related("grade", "utilisateur"), uid=uid)
    if not selectors.peut_voir(request.user, agent, roles):
        refuser(request, "agent hors périmètre", agent)
    return agent


def _exiger_gestion(request, agent):
    if not selectors.peut_gerer(request.user, agent):
        refuser(request, "gestion RH non autorisée", agent)


# --- Annuaire (spec 2.5) -------------------------------------------------------------------


@login_required
def annuaire(request):
    cis_ids = cis_accessibles(request.user)
    agents = selectors.agents_du_cis(cis_ids).prefetch_related("competences__competence", "affectations__cis")
    recherche = request.GET.get("q", "").strip()
    if recherche:
        from django.db.models import Q

        agents = agents.filter(
            Q(nom__icontains=recherche) | Q(prenom__icontains=recherche) | Q(matricule__icontains=recherche)
        )
    if statut := request.GET.get("statut"):
        agents = agents.filter(statut=statut)
    if competence := request.GET.get("competence"):
        agents = agents.filter(competences__competence_id=competence, competences__suspendue=False)
    if cis := request.GET.get("cis"):
        agents = agents.filter(affectations__cis_id=cis)
    contexte = {
        "agents": selectors.annoter_droit_coordonnees(agents.distinct(), request.user)[:300],
        "statuts": Statut.choices,
        "competences": Competence.objects.filter(sdis=sdis_de_l_instance(), active=True),
        "centres": cis_du_perimetre(cis_ids),
        "peut_creer": a_role(request.user, selectors.ROLES_GESTION_RH),
        "filtres": request.GET,
    }
    gabarit = "personnel/_annuaire_lignes.html" if request.headers.get("HX-Request") else "personnel/annuaire.html"
    return render(request, gabarit, contexte)


# --- Fiche agent (spec 2.1) ------------------------------------------------------------------


def _contexte_fiche(request, agent) -> dict:
    """Tout ce que le lecteur a le droit de voir de la fiche, à l'écran comme en PDF (mêmes règles)."""
    voir_coordonnees = selectors.peut_voir_coordonnees(request.user, agent)
    if voir_coordonnees and agent.utilisateur_id != request.user.id:
        journaliser(EvenementAudit.Action.CONSULTATION, acteur=request.user, objet=agent, apres={"coordonnees": True})
    voir_aptitude = agent.utilisateur_id == request.user.id or selectors.peut_voir(
        request.user, agent, selectors.ROLES_VOIR_APTITUDE
    )
    aptitude = selectors.aptitude_courante(agent) if voir_aptitude else None
    if aptitude and agent.utilisateur_id != request.user.id:
        journaliser(EvenementAudit.Action.CONSULTATION, acteur=request.user, objet=aptitude)
    jour = timezone.localdate()
    regles = charger_regles(agent.sdis_id)
    ctx = charger_contextes([agent.id])[agent.id]
    competences = []
    for ca in agent.competences.select_related("competence"):
        etat, precision = etat_competence(ctx, regles[ca.competence_id], regles, jour)
        competences.append({"detenue": ca, "etat": etat, "libelle_etat": LIBELLES_ETATS[etat], "precision": precision})
    return {
        "agent": agent,
        "voir_coordonnees": voir_coordonnees,
        "voir_aptitude": voir_aptitude,
        "aptitude": aptitude,
        "saisir_aptitude": selectors.peut_agir_sur_agent(request.user, agent, [Role.REFERENT_APTITUDE]),
        "peut_gerer": selectors.peut_gerer(request.user, agent),
        "competences": competences,
        "affectations": agent.affectations.select_related("cis"),
        "titres": agent.titres.select_related("type"),
        "absences": agent.absences.select_related("motif")[:20],
        "engagements": agent.engagements.all()[:10],
        "corrections": corrections.historique(agent)
        if selectors.peut_gerer(request.user, agent) or agent.utilisateur_id == request.user.id
        else [],
        "documents": agent.documents.defer("contenu_chiffre")
        if selectors.peut_gerer(request.user, agent) or agent.utilisateur_id == request.user.id
        else [],
        "echeances": selectors.echeances([agent], horizon_jours=180),
        "est_moi": agent.utilisateur_id == request.user.id,
        # Les restrictions d'aptitude : l'agent et le référent aptitude ; les RH ne voient que la décision.
        "voir_restrictions": agent.utilisateur_id == request.user.id
        or selectors.peut_voir(request.user, agent, [Role.REFERENT_APTITUDE]),
        "tailles": getattr(agent, "tailles", None),
        "peut_changer_photo": photos.peut_changer(request.user, agent),
    }


@login_required
def fiche(request, uid):
    agent = _agent(request, uid)
    return render(request, "personnel/fiche.html", _contexte_fiche(request, agent))


@login_required
def fiche_pdf(request, uid):
    """La fiche imprimable (A4, charte du CIS) : mêmes droits de lecture que la fiche à l'écran."""
    import base64

    from weasyprint import HTML

    from kazern.documents.services import charte_de

    agent = _agent(request, uid)
    contexte = _contexte_fiche(request, agent)
    image = getattr(agent, "photo_identite", None) if agent.photo_maj else None
    if image is not None and photos.peut_voir(request.user, agent):
        contexte["photo_uri"] = "data:image/jpeg;base64," + base64.b64encode(bytes(image.contenu)).decode()
    cis = selectors.cis_de_l_agent(agent)
    centre = CIS.objects.filter(pk__in=cis).select_related("groupement__sdis").order_by("nom").first() if cis else None
    contexte |= {"cis": centre, "charte": charte_de(centre) if centre else None, "edite_le": timezone.now()}
    journaliser(EvenementAudit.Action.EXPORT, acteur=request.user, objet=agent, apres={"format": "pdf"})
    html = render_to_string("personnel/fiche_pdf.html", contexte, request=request)
    reponse = HttpResponse(HTML(string=html).write_pdf(), content_type="application/pdf")
    reponse["Content-Disposition"] = f'inline; filename="fiche-{agent.matricule}.pdf"'
    return reponse


def _cis_gestion(request):
    return cis_du_perimetre(cis_accessibles(request.user, selectors.ROLES_GESTION_RH))


@login_required
def nouvel_agent(request):
    if not a_role(request.user, selectors.ROLES_GESTION_RH):
        refuser(request, "gestion RH non autorisée")
    sdis = sdis_de_l_instance()
    formulaire = forms.FormulaireNouvelAgent(request.POST or None, sdis=sdis, cis_possibles=_cis_gestion(request))
    if request.method == "POST" and formulaire.is_valid():
        with transaction.atomic():
            agent = formulaire.save(commit=False)
            agent.sdis = sdis
            services.enregistrer_agent(agent, request.user)
            AffectationCIS.objects.create(
                agent=agent,
                cis=formulaire.cleaned_data["cis"],
                principale=True,
                debut=agent.date_entree or timezone.localdate(),
            )
            email = formulaire.cleaned_data.get("email_compte")
            if email:
                utilisateur = get_user_model().objects.create_user(
                    username=agent.matricule,
                    email=email,
                    first_name=agent.prenom,
                    last_name=agent.nom,
                    is_active=False,
                )
                agent.utilisateur = utilisateur
                agent.save(update_fields=["utilisateur"])
                Habilitation.objects.create(
                    utilisateur=utilisateur, role=Role.AGENT, cis=formulaire.cleaned_data["cis"]
                )
                transaction.on_commit(lambda: inviter(utilisateur, request.user))
        messages.success(request, f"Fiche de {agent.nom_complet} créée.")
        return redirect("personnel:fiche", uid=agent.uid)
    return render(request, "personnel/formulaire.html", {"formulaire": formulaire, "titre": "Nouvel agent"})


@login_required
def modifier_agent(request, uid):
    agent = _agent(request, uid)
    _exiger_gestion(request, agent)
    avant = services.instantane(agent)
    formulaire = forms.FormulaireAgent(request.POST or None, instance=agent, sdis=agent.sdis)
    if request.method == "POST" and formulaire.is_valid():
        services.enregistrer_agent(formulaire.save(commit=False), request.user, avant)
        messages.success(request, "Fiche mise à jour.")
        return redirect("personnel:fiche", uid=agent.uid)
    return render(
        request,
        "personnel/formulaire.html",
        {"formulaire": formulaire, "titre": f"Modifier {agent.nom_complet}", "agent": agent},
    )


# --- Ajouts sur la fiche ------------------------------------------------------------------------

AJOUTS = {
    "affectation": ("Ajouter une affectation", forms.FormulaireAffectation),
    "grade": ("Changer de grade", forms.FormulaireGrade),
    "engagement": ("Renouveler l'engagement", forms.FormulaireEngagement),
    "titre": ("Ajouter un permis ou une habilitation", forms.FormulaireTitre),
    "absence": ("Déclarer une absence", forms.FormulaireAbsence),
    "competence": ("Ajouter une compétence", FormulaireCompetenceAgent),
    "seance": ("Saisir des heures FMPA ou de manœuvre", FormulaireSeance),
}


@login_required
def ajouter(request, uid, nature):
    if nature not in AJOUTS:
        return redirect("personnel:fiche", uid=uid)
    agent = _agent(request, uid)
    # Un agent peut déclarer ses propres absences ; le reste relève de la gestion RH.
    if not (nature == "absence" and agent.utilisateur_id == request.user.id):
        _exiger_gestion(request, agent)
    titre, classe = AJOUTS[nature]
    options = {}
    if nature == "affectation":
        options["cis_possibles"] = _cis_gestion(request)
    if nature in ("competence", "seance"):
        options["sdis"] = agent.sdis
    formulaire = classe(request.POST or None, **options)
    if nature == "grade":
        formulaire.fields["grade"].queryset = agent.sdis.grades.all()
    elif nature == "titre":
        formulaire.fields["type"].queryset = agent.sdis.types_titres.all()
    elif nature == "absence":
        formulaire.fields["motif"].queryset = agent.sdis.motifs_absence.all()
    if request.method == "POST" and formulaire.is_valid():
        objet = formulaire.save(commit=False)
        objet.agent = agent
        if nature == "absence":
            objet.saisie_par = request.user
        if nature == "seance":
            objet.saisie_par = request.user
        try:
            objet.full_clean()
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            objet.save()
            formulaire.save_m2m()
            if nature == "grade":
                agent.grade = objet.grade
                agent.save(update_fields=["grade"])
            if nature == "engagement" and (agent.date_sortie is None or agent.date_sortie < objet.fin):
                agent.date_sortie = objet.fin
                agent.save(update_fields=["date_sortie"])
            journaliser(EvenementAudit.Action.CREATION, acteur=request.user, objet=objet, apres={"agent": agent.pk})
            messages.success(request, "Enregistré.")
            return redirect("personnel:fiche", uid=agent.uid)
    return render(request, "personnel/formulaire.html", {"formulaire": formulaire, "titre": titre, "agent": agent})


class FormulaireMotif(django_forms.Form):
    motif = django_forms.CharField(
        label="Motif",
        max_length=300,
        widget=django_forms.Textarea(attrs={"rows": 2}),
        help_text="Obligatoire : il reste dans l'historique de la fiche.",
    )


def _formulaire_fin(nature):
    from kazern.core.formulaires import DateHeureInput, DateInput

    if nature == "absence":
        champ = django_forms.DateTimeField(
            label="Nouvelle fin", widget=DateHeureInput(), input_formats=["%Y-%m-%dT%H:%M"]
        )
    else:
        champ = django_forms.DateField(label="Nouvelle fin", widget=DateInput())
    return type("FormulaireFin", (FormulaireMotif,), {"fin": champ, "field_order": ["fin", "motif"]})


@login_required
def corriger(request, uid, nature, pk, action):
    """Corriger, terminer par anticipation ou annuler une absence, un titre, un engagement (T104, RF-29)."""
    if nature not in corrections.NATURES or action not in corrections.ACTIONS:
        return redirect("personnel:fiche", uid=uid)
    agent = _agent(request, uid)
    spec = corrections.NATURES[nature]
    objet = get_object_or_404(spec.modele, pk=pk, agent=agent)
    if not corrections.peut_corriger(request.user, objet):
        refuser(request, f"{action} d'une ligne {nature} non autorisée", objet)
    donnees = request.POST or None
    if action == "corriger":
        formulaire = spec.formulaire(donnees, instance=objet)
        if nature == "titre":
            formulaire.fields["type"].queryset = agent.sdis.types_titres.all()
        elif nature == "absence":
            formulaire.fields["motif"].queryset = agent.sdis.motifs_absence.all()
        justification = FormulaireMotif(donnees, prefix="correction")
    elif action == "terminer":
        formulaire, justification = None, _formulaire_fin(nature)(donnees)
    else:
        formulaire, justification = None, FormulaireMotif(donnees)
    if request.method == "POST" and justification.is_valid() and (formulaire is None or formulaire.is_valid()):
        motif = justification.cleaned_data["motif"]
        try:
            if action == "corriger":
                corrections.corriger(objet, request.user, formulaire, motif)
            elif action == "terminer":
                corrections.terminer(objet, request.user, justification.cleaned_data["fin"], motif)
            else:
                corrections.annuler(objet, request.user, motif)
        except ValidationError as erreur:
            (formulaire or justification).add_error(None, erreur)
        else:
            messages.success(
                request,
                {
                    "corriger": "Correction enregistrée.",
                    "terminer": "Fin anticipée enregistrée.",
                    "annuler": "Saisie annulée.",
                }[action],
            )
            return redirect("personnel:fiche", uid=agent.uid)
    return render(
        request,
        "personnel/correction.html",
        {
            "agent": agent,
            "objet": objet,
            "titre": f"{corrections.ACTIONS[action]} : {spec.libelle}",
            "action": action,
            "formulaire": formulaire,
            "justification": justification,
        },
    )


@login_required
def saisir_aptitude(request, uid):
    agent = _agent(request, uid, [Role.REFERENT_APTITUDE])
    if not selectors.peut_agir_sur_agent(request.user, agent, [Role.REFERENT_APTITUDE]):
        refuser(request, "saisie d'aptitude hors périmètre", agent)
    formulaire = forms.FormulaireAptitude(request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        try:
            services.saisir_aptitude(agent, request.user, **formulaire.cleaned_data)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        except PermissionError:
            refuser(request, "saisie d'aptitude réservée", agent)
        else:
            messages.success(request, "Décision d'aptitude enregistrée.")
            return redirect("personnel:fiche", uid=agent.uid)
    return render(
        request, "personnel/formulaire.html", {"formulaire": formulaire, "titre": "Décision d'aptitude", "agent": agent}
    )


@login_required
def deposer_document(request, uid):
    agent = _agent(request, uid)
    _exiger_gestion(request, agent)
    formulaire = forms.FormulaireDocument(request.POST or None, request.FILES or None)
    if request.method == "POST" and formulaire.is_valid():
        donnees = formulaire.cleaned_data
        try:
            services.deposer_document(agent, request.user, donnees.pop("fichier"), **donnees)
        except ValidationError as erreur:
            formulaire.add_error("fichier", erreur)
        else:
            messages.success(request, "Document déposé et chiffré.")
            return redirect("personnel:fiche", uid=agent.uid)
    return render(
        request,
        "personnel/formulaire.html",
        {"formulaire": formulaire, "titre": "Déposer un document", "agent": agent, "multipart": True},
    )


@login_required
def telecharger_document(request, uid, pk):
    agent = _agent(request, uid)
    if not (selectors.peut_gerer(request.user, agent) or agent.utilisateur_id == request.user.id):
        refuser(request, "document non autorisé", agent)
    document = get_object_or_404(Document, pk=pk, agent=agent)
    reponse = HttpResponse(services.lire_document(document, request.user), content_type=document.type_mime)
    reponse["Content-Disposition"] = f'attachment; filename="{document.nom_fichier}"'
    reponse["Cache-Control"] = "no-store"
    return reponse


@login_required
@require_POST
def inviter_agent(request, uid):
    agent = _agent(request, uid)
    _exiger_gestion(request, agent)
    if agent.utilisateur is None or not agent.utilisateur.email:
        messages.error(request, "Ajoutez d'abord un compte avec une adresse e-mail.")
    else:
        inviter(agent.utilisateur, request.user)
        messages.success(request, f"Invitation envoyée à {agent.utilisateur.email}.")
    return redirect("personnel:fiche", uid=agent.uid)


# --- Échéances (spec 2.4) ---------------------------------------------------------------------


@login_required
def tableau_echeances(request):
    roles = (*selectors.ROLES_GESTION_RH, Role.REFERENT_FORMATION)
    if not a_role(request.user, roles):
        refuser(request, "tableau des échéances réservé")
    horizon = int(request.GET.get("horizon", 90)) if request.GET.get("horizon", "90").isdigit() else 90
    agents = selectors.agents_du_cis(cis_accessibles(request.user, roles)).prefetch_related(
        "titres__type", "engagements"
    )
    return render(
        request, "personnel/echeances.html", {"echeances": selectors.echeances(agents, horizon), "horizon": horizon}
    )


# --- Mes données (spec 2.5) ------------------------------------------------------------------


@login_required
def mes_donnees(request):
    agent = Agent.objects.filter(utilisateur=request.user).first()
    if agent is None:
        return render(request, "personnel/mes_donnees.html", {"agent": None})
    formulaire = forms.FormulaireRectification(request.POST or None)
    if request.method == "POST" and formulaire.is_valid():
        demande = formulaire.save(commit=False)
        demande.agent = agent
        demande.save()
        journaliser(EvenementAudit.Action.CREATION, acteur=request.user, objet=demande)
        messages.success(request, "Demande de rectification transmise au gestionnaire RH.")
        return redirect("personnel:mes_donnees")
    return render(
        request,
        "personnel/mes_donnees.html",
        {
            "agent": agent,
            "formulaire": formulaire,
            "demandes": agent.demandes_rectification.all(),
        },
    )


@login_required
def demandes_rectification(request):
    if not a_role(request.user, selectors.ROLES_GESTION_RH):
        refuser(request, "réservé RH")
    cis_ids = cis_accessibles(request.user, selectors.ROLES_GESTION_RH)
    demandes = DemandeRectification.objects.filter(agent__in=selectors.agents_du_cis(cis_ids)).select_related("agent")
    if request.method == "POST":
        demande = get_object_or_404(demandes, pk=request.POST.get("demande"))
        demande.etat = (
            request.POST.get("etat") if request.POST.get("etat") in DemandeRectification.Etat.values else demande.etat
        )
        demande.reponse = request.POST.get("reponse", "")[:2000]
        demande.traitee_le = timezone.now()
        demande.save()
        journaliser(
            EvenementAudit.Action.MODIFICATION, acteur=request.user, objet=demande, apres={"etat": demande.etat}
        )
        return redirect("personnel:demandes")
    return render(request, "personnel/demandes.html", {"demandes": demandes})


# --- Espace du sapeur : compétences, obligations ------------------------------------------------


def _mon_agent(request):
    return Agent.objects.filter(utilisateur=request.user).select_related("grade").first()


@login_required
def mes_competences(request):
    agent = _mon_agent(request)
    if agent is None:
        return render(request, "personnel/mes_competences.html", {"agent": None})
    lignes = espace.competences(agent)
    return render(
        request,
        "personnel/mes_competences.html",
        {
            "agent": agent,
            "competences": lignes,
            "a_jour": sum(c["etat"] == "valide" for c in lignes),
            "postes": espace.postes_tenables(agent, selectors.cis_de_l_agent(agent)),
        },
    )


@login_required
def mes_obligations(request):
    agent = _mon_agent(request)
    if agent is None:
        return render(request, "personnel/mes_obligations.html", {"agent": None})
    liste = espace.obligations(agent)
    return render(
        request,
        "personnel/mes_obligations.html",
        {
            "agent": agent,
            "groupes": espace.regrouper(liste),
            "compte": {etat: sum(o.etat == etat for o in liste) for etat in espace.ORDRE_ETATS},
            "etats": espace.ETATS,
        },
    )


# --- Synthèse par grade (chefs de garde, chefs de centre, RH) -----------------------------------

ROLES_PAR_GRADE = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.GESTIONNAIRE_RH, Role.ADMINISTRATEUR)


@login_required
def par_grade(request):
    if not a_role(request.user, ROLES_PAR_GRADE):
        refuser(request, "synthèse par grade réservée")
    from kazern.core.vues import choisir_cis

    cis, centres = choisir_cis(request, ROLES_PAR_GRADE)
    agents = selectors.agents_du_cis([cis.pk]).filter(actif=True).prefetch_related("engagements", "titres__type")
    lignes = espace.par_grade(agents)
    return render(
        request,
        "personnel/par_grade.html",
        {"cis": cis, "centres": centres, "lignes": lignes},
    )


# --- Photo d'identité ---------------------------------------------------------------------------


@login_required
def photo(request, uid):
    agent = get_object_or_404(Agent.objects.select_related("photo_identite"), uid=uid)
    if not photos.peut_voir(request.user, agent):
        refuser(request, "photo hors périmètre", agent)
    image = getattr(agent, "photo_identite", None)
    if image is None:
        from django.http import Http404

        raise Http404("Pas de photo")
    reponse = HttpResponse(bytes(image.contenu), content_type="image/jpeg")
    reponse["Cache-Control"] = "private, max-age=86400"
    reponse["X-Content-Type-Options"] = "nosniff"
    return reponse


@login_required
@require_POST
def changer_photo(request, uid):
    agent = get_object_or_404(Agent, uid=uid)
    if not photos.peut_changer(request.user, agent):
        refuser(request, "photo non modifiable", agent)
    retour = request.POST.get("retour") == "mes_donnees" and agent.utilisateur_id == request.user.id
    if request.POST.get("action") == "retirer":
        photos.retirer(agent, request.user)
        messages.success(request, "Photo retirée.")
    elif fichier := request.FILES.get("photo"):
        try:
            photos.enregistrer(agent, fichier, request.user)
            messages.success(request, "Photo enregistrée.")
        except ValidationError as erreur:
            messages.error(request, " ".join(erreur.messages))
    else:
        messages.error(request, "Choisissez une photo.")
    return redirect("personnel:mes_donnees") if retour else redirect("personnel:fiche", uid=agent.uid)
