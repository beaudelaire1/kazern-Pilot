"""Vues du registre, de la main courante et des rapports (spec 7.1, 7.4, 8) : contrôle rôle + périmètre."""

from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import choisir_cis, exiger, refuser
from kazern.materiel.models import Engin, StatutEngin
from kazern.personnel.models import Agent
from kazern.planning.views import libelle_mois

from . import forms, services
from .models import (
    CHAMPS_PAR_NATURE,
    EvenementMainCourante,
    Intervention,
    Nature,
    Passation,
    PersonnelEngage,
    Rapport,
)

ROLES_LECTURE = (Role.CHEF_AGRES, Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ENCADREMENT, Role.ADMINISTRATEUR)
ROLES_SAISIE = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
ROLES_VALIDATION = (Role.CHEF_GARDE, Role.CHEF_CENTRE)
ROLES_MAIN_COURANTE = (Role.CHEF_GARDE, Role.CHEF_CENTRE)
ROLES_STATISTIQUES = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ENCADREMENT, Role.ADMINISTRATEUR)
NATURES_ICONES = {"sap": "personnes", "incendie": "flamme", "avp": "engin", "divers": "liste"}


def _mois(request) -> date:
    try:
        annee, mois = request.GET.get("mois", "").split("-")
        return date(int(annee), int(mois), 1)
    except (ValueError, TypeError):
        return timezone.localdate().replace(day=1)


def _onglets(request, cis) -> dict:
    return {
        "cis": cis,
        "saisie": a_role(request.user, ROLES_SAISIE, cis.pk),
        "main_courante": a_role(request.user, ROLES_LECTURE, cis.pk),
        "statistiques": a_role(request.user, ROLES_STATISTIQUES, cis.pk),
    }


def _agent(request):
    return Agent.objects.filter(utilisateur=request.user).first()


# --- Registre -----------------------------------------------------------------------------------


@login_required
def registre(request):
    if not cis_accessibles(request.user, ROLES_LECTURE):
        return mes_interventions(request)
    cis, centres = choisir_cis(request, ROLES_LECTURE)
    mois = _mois(request)
    debut, fin = services.periode(mois, mois + relativedelta(months=1) - timedelta(days=1))
    qs = Intervention.objects.filter(cis=cis, alerte__gte=debut, alerte__lt=fin)
    nature = request.GET.get("nature", "")
    if nature in Nature.values:
        qs = qs.filter(nature=nature)
    recherche = request.GET.get("q", "")
    if recherche.strip():
        qs = services.chercher(Intervention.objects.filter(cis=cis), recherche)
    interventions = list(
        qs.prefetch_related(
            Prefetch("engins", queryset=services.EnginEngage.objects.select_related("engin")),
            Prefetch(
                "rapports", queryset=Rapport.objects.exclude(statut=Rapport.Statut.REMPLACE).select_related("engin")
            ),
        ).annotate(effectif=Count("personnel", distinct=True))[:200]
    )
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "mois": mois,
        "libelle_mois": libelle_mois(mois),
        "precedent": mois - relativedelta(months=1),
        "suivant": mois + relativedelta(months=1) if mois < timezone.localdate().replace(day=1) else None,
        "interventions": interventions,
        "natures": Nature.choices,
        "nature": nature,
        "recherche": recherche,
        "compte": services.rapports_a_traiter([cis.pk]) | {"interventions": len(interventions)},
        "icones": NATURES_ICONES,
    }
    return render(request, "registre/registre.html", contexte)


def mes_interventions(request):
    """Un agent sans rôle d'encadrement voit ses interventions et les rapports qu'il doit rédiger."""
    agent = _agent(request)
    if agent is None:
        refuser(request, "aucun agent rattaché")
    engagements = (
        PersonnelEngage.objects.filter(agent=agent)
        .select_related("intervention__cis", "engin")
        .order_by("-intervention__alerte")[:50]
    )
    a_rediger = [
        r
        for r in Rapport.objects.filter(statut=Rapport.Statut.BROUILLON, intervention__personnel__agent=agent)
        .select_related("intervention", "engin")
        .distinct()
        if request.user in services.redacteurs(r)
    ]
    aujourd_hui = timezone.localdate()
    activite = services.activite_agent(agent, aujourd_hui.replace(month=1, day=1), aujourd_hui)
    return render(
        request,
        "registre/mes_interventions.html",
        {"engagements": engagements, "a_rediger": a_rediger, "activite": activite, "annee": aujourd_hui.year},
    )


@login_required
def saisie(request):
    cis, centres = choisir_cis(request, ROLES_SAISIE)
    formulaire = forms.FormulaireIntervention(request.POST or None, initial={"alerte": _alerte_initiale(request)})
    if request.method == "POST" and formulaire.is_valid():
        alerte = formulaire.cleaned_data["alerte"]
        pre = services.pre_remplir(cis, alerte)
        ids_engins = {int(x) for x in request.POST.getlist("engins") if x.isdigit()}
        engins = list(Engin.objects.filter(cis=cis, pk__in=ids_engins).order_by("ordre"))
        ids_personnel = {int(x) for x in request.POST.getlist("personnel") if x.isdigit()}
        personnel = []
        for a in pre.personnel:
            if a.agent_id in ids_personnel:
                engin = a.engin if a.engin in engins else None
                personnel.append(
                    (a.agent, engin, a.poste.fonction if a.poste else "", a.poste.libelle if a.poste else "")
                )
                ids_personnel.discard(a.agent_id)
        autres = Agent.objects.filter(pk__in=ids_personnel, affectations__cis=cis).distinct()
        personnel += [(agent, None, "", "Renfort") for agent in autres]
        try:
            intervention = services.enregistrer_intervention(
                cis, formulaire.donnees_intervention(), engins=engins, personnel=personnel, par=request.user
            )
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                for champ, erreurs in exc.error_dict.items():
                    formulaire.add_error(champ if champ in formulaire.fields else None, erreurs)
            else:
                formulaire.add_error(None, exc.messages)
        else:
            messages.success(
                request,
                f"Intervention {intervention.numero_systel} enregistrée : {intervention.rapports.count()} rapport(s) à rédiger.",
            )
            if request.POST.get("suite") == "autre":
                return redirect(f"{reverse('registre:saisie')}?cis={cis.pk}")
            return redirect("registre:intervention", intervention.pk)
    alerte = (
        formulaire.cleaned_data.get("alerte") if formulaire.is_bound and hasattr(formulaire, "cleaned_data") else None
    )
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "formulaire": formulaire,
        "engagement": _contexte_engagement(request, cis, alerte or _alerte_initiale(request)),
        "communes": _communes(cis),
    }
    return render(request, "registre/saisie.html", contexte)


def _alerte_initiale(request) -> datetime:
    return timezone.localtime().replace(second=0, microsecond=0) - timedelta(hours=1)


def _communes(cis) -> list[str]:
    return list(
        Intervention.objects.filter(cis=cis).values_list("commune", flat=True).distinct().order_by("commune")[:60]
    )


def _contexte_engagement(request, cis, alerte) -> dict:
    pre = services.pre_remplir(cis, alerte)
    coches_engins = (
        {int(x) for x in request.POST.getlist("engins") if x.isdigit()} if request.method == "POST" else None
    )
    coches_personnel = (
        {int(x) for x in request.POST.getlist("personnel") if x.isdigit()} if request.method == "POST" else None
    )
    engins = list(Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME).order_by("ordre"))
    garde = {e.pk for e in pre.engins}
    lignes = []
    for e in engins:
        equipage = [a for a in pre.personnel if a.engin_id == e.pk]
        coche = (
            (e.pk in coches_engins)
            if coches_engins is not None
            else e.pk in garde and e.statut == StatutEngin.EN_SERVICE
        )
        lignes.append(
            {
                "engin": e,
                "coche": coche,
                "equipage": [
                    {
                        "affectation": a,
                        "coche": (a.agent_id in coches_personnel) if coches_personnel is not None else coche,
                    }
                    for a in equipage
                ],
            }
        )
    sans_engin = [a for a in pre.personnel if a.engin_id is None]
    deja = {a.agent_id for a in pre.personnel}
    renforts = (
        Agent.objects.filter(affectations__cis=cis, actif=True)
        .exclude(pk__in=deja)
        .select_related("grade")
        .distinct()
        .order_by("nom", "prenom")
    )
    return {
        "creneau": pre.creneau,
        "lignes": lignes,
        "sans_engin": sans_engin,
        "renforts": renforts,
        "renforts_coches": coches_personnel or set(),
        "alerte": alerte,
    }


@login_required
def engagement(request):
    """Fragment htmx : engins et équipage de la garde à l'heure d'alerte saisie."""
    cis, _ = choisir_cis(request, ROLES_SAISIE)
    try:
        alerte = timezone.make_aware(datetime.strptime(request.GET.get("alerte", ""), "%Y-%m-%dT%H:%M"))
    except ValueError:
        alerte = _alerte_initiale(request)
    return render(
        request, "registre/_engagement.html", {"engagement": _contexte_engagement(request, cis, alerte), "cis": cis}
    )


def _verifier_lecture_intervention(request, intervention):
    if a_role(request.user, ROLES_LECTURE, intervention.cis_id):
        return
    agent = _agent(request)
    if agent and intervention.personnel.filter(agent=agent).exists():
        return
    refuser(request, "intervention hors périmètre", intervention)


@login_required
def intervention(request, pk):
    intervention = get_object_or_404(Intervention.objects.select_related("cis", "creneau__modele", "cree_par"), pk=pk)
    _verifier_lecture_intervention(request, intervention)
    rapports = list(
        intervention.rapports.exclude(statut=Rapport.Statut.REMPLACE).select_related("engin", "redacteur", "valide_par")
    )
    personnel = intervention.personnel.select_related("agent__grade", "engin")
    contexte = {
        "intervention": intervention,
        "cis": intervention.cis,
        "rapports": rapports,
        "personnel": personnel,
        "jalons": [
            ("Alerte", intervention.alerte, None),
            ("Départ", intervention.depart, intervention.delai_depart),
            ("Arrivée", intervention.arrivee, intervention.delai_arrivee),
            ("Fin", intervention.fin, intervention.duree_sur_place),
            ("Retour", intervention.retour, None),
        ],
        "icone_nature": NATURES_ICONES[intervention.nature],
        "evenements": EvenementMainCourante.objects.filter(intervention=intervention).select_related("auteur"),
    }
    return render(request, "registre/intervention.html", contexte)


# --- Rapports -----------------------------------------------------------------------------------


def _droits_rapport(request, rapport) -> dict:
    cis_id = rapport.intervention.cis_id
    redacteur = rapport.statut == Rapport.Statut.BROUILLON and (
        request.user in services.redacteurs(rapport) or a_role(request.user, ROLES_VALIDATION, cis_id)
    )
    valideur = a_role(request.user, ROLES_VALIDATION, cis_id)
    return {
        "rediger": redacteur,
        "valider": valideur and rapport.statut == Rapport.Statut.A_VALIDER,
        "corriger": valideur and rapport.statut == Rapport.Statut.VERROUILLE,
    }


@login_required
def rapport(request, pk):
    rapport = get_object_or_404(
        Rapport.objects.select_related(
            "intervention__cis__groupement", "engin", "redacteur", "valide_par", "precedent"
        ),
        pk=pk,
    )
    intervention = rapport.intervention
    droits = _droits_rapport(request, rapport)
    if not (droits["rediger"] or a_role(request.user, ROLES_LECTURE, intervention.cis_id)):
        _verifier_lecture_intervention(request, intervention)
    cis = intervention.cis
    formulaire = victimes = materiels = None
    if droits["rediger"]:
        donnees = (
            request.POST
            if request.method == "POST" and request.POST.get("action") in ("enregistrer", "soumettre")
            else None
        )
        formulaire = forms.FormulaireRapport(donnees, instance=rapport)
        victimes = forms.VictimesFormSet(donnees, instance=rapport, prefix="victimes")
        materiels = forms.MaterielsFormSet(donnees, instance=rapport, prefix="materiels", form_kwargs={"cis": cis})
        if donnees is not None:
            if formulaire.is_valid() and victimes.is_valid() and materiels.is_valid():
                with transaction.atomic():
                    rapport = formulaire.save(commit=False)
                    rapport.redacteur = rapport.redacteur or request.user
                    rapport.save()
                    victimes.save()
                    materiels.save()
                if request.POST["action"] == "soumettre":
                    try:
                        services.soumettre(rapport, request.user)
                    except ValidationError as exc:
                        messages.error(request, " ".join(exc.messages))
                        return redirect("registre:rapport", rapport.pk)
                    messages.success(request, "Rapport transmis pour validation.")
                    return redirect("registre:intervention", intervention.pk)
                messages.success(request, "Brouillon enregistré.")
                return redirect("registre:rapport", rapport.pk)
            messages.error(request, "Le rapport contient des erreurs : corrigez les champs signalés.")
    versions = []
    v = rapport.precedent
    while v is not None:
        versions.append(v)
        v = v.precedent
    suivant = Rapport.objects.filter(precedent=rapport).first()
    contexte = {
        "rapport": rapport,
        "intervention": intervention,
        "cis": cis,
        "droits": droits,
        "formulaire": formulaire,
        "victimes": victimes,
        "materiels": materiels,
        "versions": versions,
        "suivant": suivant,
        "details": _details_lisibles(rapport),
        "equipage": intervention.personnel.filter(Q(engin=rapport.engin) if rapport.engin_id else Q()).select_related(
            "agent__grade"
        ),
        "icone_nature": NATURES_ICONES[intervention.nature],
        "formulaire_motif": forms.FormulaireMotif(),
    }
    return render(request, "registre/rapport.html", contexte)


def _details_lisibles(rapport) -> list[tuple[str, str]]:
    lignes = []
    for cle, libelle, genre, _ in CHAMPS_PAR_NATURE.get(rapport.intervention.nature, []):
        valeur = (rapport.details or {}).get(cle)
        if valeur in (None, ""):
            continue
        if genre == "booleen":
            valeur = "Oui" if valeur else "Non"
        elif isinstance(valeur, float) and valeur.is_integer():
            valeur = int(valeur)
        lignes.append((libelle, valeur))
    return lignes


@login_required
@require_POST
def decision(request, pk, action):
    rapport = get_object_or_404(Rapport.objects.select_related("intervention__cis"), pk=pk)
    exiger(request, ROLES_VALIDATION, rapport.intervention.cis_id, rapport)
    commentaire = request.POST.get("commentaire", "")
    try:
        if action == "valider":
            services.valider(rapport, request.user, commentaire)
            messages.success(request, "Rapport validé et verrouillé. Le matériel consommé a été décompté du stock.")
            from kazern.core.vues import rediriger_suivant

            return rediriger_suivant(request, reverse("registre:rapport", args=[rapport.pk]))
        if action == "renvoyer":
            services.renvoyer(rapport, request.user, commentaire)
            messages.success(request, "Rapport renvoyé au rédacteur.")
            return redirect("registre:rapport", rapport.pk)
        if action == "corriger":
            nouveau = services.corriger(rapport, request.user, commentaire)
            messages.success(request, f"Version {nouveau.version} ouverte : l'ancienne reste consultable.")
            return redirect("registre:rapport", nouveau.pk)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("registre:rapport", rapport.pk)
    refuser(request, "action inconnue", rapport)


@login_required
def rapport_pdf(request, pk):
    rapport = get_object_or_404(
        Rapport.objects.select_related("intervention__cis__groupement__sdis", "engin", "redacteur", "valide_par"), pk=pk
    )
    _verifier_lecture_intervention(request, rapport.intervention)
    from weasyprint import HTML

    html = render_to_string(
        "registre/rapport_pdf.html",
        {
            "rapport": rapport,
            "intervention": rapport.intervention,
            "details": _details_lisibles(rapport),
            "equipage": rapport.intervention.personnel.filter(
                Q(engin=rapport.engin) if rapport.engin_id else Q()
            ).select_related("agent__grade"),
            "edite_le": timezone.now(),
        },
        request=request,
    )
    pdf = HTML(string=html, base_url=request.build_absolute_uri("/")).write_pdf()
    reponse = HttpResponse(pdf, content_type="application/pdf")
    nom = f"rapport-{rapport.intervention.numero_systel}-{rapport.engin.indicatif if rapport.engin_id else 'cis'}-v{rapport.version}"
    reponse["Content-Disposition"] = f'inline; filename="{nom.replace(" ", "_")}.pdf"'
    return reponse


@login_required
def a_valider(request):
    cis, centres = choisir_cis(request, ROLES_LECTURE)
    rapports = (
        Rapport.objects.filter(intervention__cis=cis, statut__in=[Rapport.Statut.A_VALIDER, Rapport.Statut.BROUILLON])
        .select_related("intervention", "engin", "redacteur")
        .order_by("statut", "intervention__alerte")
    )
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "a_valider": [r for r in rapports if r.statut == Rapport.Statut.A_VALIDER],
        "brouillons": [r for r in rapports if r.statut == Rapport.Statut.BROUILLON],
        "peut_valider": a_role(request.user, ROLES_VALIDATION, cis.pk),
    }
    return render(request, "registre/a_valider.html", contexte)


# --- Main courante et passation ---------------------------------------------------------------


@login_required
def main_courante(request):
    cis, centres = choisir_cis(request, ROLES_LECTURE)
    ecriture = a_role(request.user, ROLES_MAIN_COURANTE, cis.pk)
    formulaire = forms.FormulaireEvenement(request.POST or None)
    if request.method == "POST":
        exiger(request, ROLES_MAIN_COURANTE, cis.pk)
        if formulaire.is_valid():
            d = formulaire.cleaned_data
            rectifie = None
            if d.get("rectifie"):
                rectifie = get_object_or_404(EvenementMainCourante, pk=d["rectifie"], cis=cis)
            try:
                services.ajouter_evenement(
                    cis, d["categorie"], d["texte"], request.user, horodatage=d.get("horodatage"), rectifie=rectifie
                )
            except ValidationError as exc:
                formulaire.add_error(None, exc.messages)
            else:
                messages.success(request, "Événement ajouté à la main courante.")
                return redirect(f"{reverse('registre:main_courante')}?cis={cis.pk}")
    try:
        jour = date.fromisoformat(request.GET.get("jour", ""))
    except ValueError:
        jour = timezone.localdate()
    debut, fin = services.periode(jour - timedelta(days=2), jour)
    evenements = (
        EvenementMainCourante.objects.filter(cis=cis, horodatage__gte=debut, horodatage__lt=fin)
        .select_related("auteur", "rectifie", "intervention")
        .prefetch_related("rectifications")
    )
    par_jour: dict[date, list] = {}
    for e in evenements:
        par_jour.setdefault(timezone.localtime(e.horodatage).date(), []).append(e)
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "ecriture": ecriture,
        "formulaire": formulaire,
        "jours": sorted(par_jour.items(), reverse=True),
        "jour": jour,
        "veille": jour - timedelta(days=3),
        "lendemain": jour + timedelta(days=3) if jour < timezone.localdate() else None,
        "derniere_passation": Passation.objects.filter(cis=cis).select_related("auteur", "recue_par").first(),
    }
    return render(request, "registre/main_courante.html", contexte)


@login_required
def passation(request):
    cis, centres = choisir_cis(request, ROLES_LECTURE)
    ecriture = a_role(request.user, ROLES_MAIN_COURANTE, cis.pk)
    formulaire = forms.FormulairePassation(request.POST or None)
    if request.method == "POST":
        exiger(request, ROLES_MAIN_COURANTE, cis.pk)
        if formulaire.is_valid():
            try:
                services.creer_passation(cis, request.user, **formulaire.cleaned_data)
            except ValidationError as exc:
                formulaire.add_error(None, exc.messages)
            else:
                messages.success(request, "Passation enregistrée : la garde montante peut en accuser réception.")
                return redirect(f"{reverse('registre:passation')}?cis={cis.pk}")
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "ecriture": ecriture,
        "formulaire": formulaire,
        "etat": services.etat_pour_passation(cis),
        "passations": Passation.objects.filter(cis=cis).select_related("auteur", "recue_par")[:10],
    }
    return render(request, "registre/passation.html", contexte)


@login_required
@require_POST
def accuser_reception(request, pk):
    passation = get_object_or_404(Passation, pk=pk)
    exiger(request, ROLES_MAIN_COURANTE, passation.cis_id, passation)
    try:
        services.accuser_reception(passation, request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Réception de la passation enregistrée.")
    return redirect(f"{reverse('registre:passation')}?cis={passation.cis_id}")


# --- Statistiques (spec 8.5) ---------------------------------------------------------------------


@login_required
def statistiques(request):
    cis, centres = choisir_cis(request, ROLES_STATISTIQUES)
    mois = _mois(request)
    fin = min(mois + relativedelta(months=1) - timedelta(days=1), timezone.localdate())
    stats = services.statistiques(cis, mois, fin)
    maximum = max(stats["par_nature"].values() or [0]) or 1
    natures = [
        {
            "code": code,
            "libelle": libelle,
            "n": stats["par_nature"][code],
            "max": maximum,
            "icone": NATURES_ICONES[code],
        }
        for code, libelle in Nature.choices
    ]
    max_agent = max((a["n"] for a in stats["agents"]), default=1)
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "mois": mois,
        "libelle_mois": libelle_mois(mois),
        "precedent": mois - relativedelta(months=1),
        "suivant": mois + relativedelta(months=1) if mois < timezone.localdate().replace(day=1) else None,
        "stats": stats,
        "en_attente": stats["total"] - stats["validees"],
        "natures": natures,
        "max_agent": max_agent,
    }
    return render(request, "registre/statistiques.html", contexte)
