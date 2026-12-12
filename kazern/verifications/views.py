"""Vues des fiches de vérification (spec 10) : concepteur, saisie hors ligne, suivi, conflits."""

import json
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Case, Q, When
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.comptes.hors_ligne import ENTETE_COMPTE, compte_de
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import choisir_cis, exiger, refuser
from kazern.materiel.models import Article, Engin, Fonction, StatutEngin

from . import forms, services
from .models import Conflit, Fiche, Gabarit, Periodicite, PhotoFiche, Planification, TypeElement

ROLES_CONCEPTION = (Role.REFERENT_MATERIEL, Role.ADMINISTRATEUR)
ROLES_SUIVI = (Role.CHEF_GARDE, Role.REFERENT_MATERIEL, Role.ADMINISTRATEUR)
PERIODES = {"jour": "Aujourd'hui", "semaine": "7 derniers jours", "mois": "30 derniers jours"}


def _agent(request):
    return getattr(request.user, "agent", None)


def _cis_lisibles(request) -> set[int]:
    return cis_accessibles(request.user)


def droit(request, objet, cache: dict | None = None) -> services.DroitSaisie:
    """Droit de remplir une fiche (ou de vérifier un engin) : de garde et qualifié, voir services.

    `cache` évite de réévaluer l'éligibilité pour chaque fiche d'une même partie d'un même type d'engin.
    """
    if objet.cis_id not in _cis_lisibles(request):
        return services.DroitSaisie(False, "Centre hors périmètre.")
    if isinstance(objet, Fiche):
        engin, fonction = objet.engin, objet.fonction
    else:
        engin, fonction = objet, ""
    cle = (objet.cis_id, engin.type_id if engin else None, fonction)
    if cache is not None and cle in cache:
        return cache[cle]
    resultat = services.droit_de_saisie(
        _agent(request), cis_id=objet.cis_id, engin=engin, fonction=fonction, memo=cache
    )
    if cache is not None:
        cache[cle] = resultat
    return resultat


def peut_saisir(request, objet, cache: dict | None = None) -> bool:
    return bool(droit(request, objet, cache))


def _onglets(request, cis):
    return {
        "cis": cis,
        "onglet_suivi": a_role(request.user, ROLES_SUIVI, cis.pk),
        "onglet_conception": a_role(request.user, ROLES_CONCEPTION, cis.pk),
    }


# --- Mes vérifications -------------------------------------------------------------------


def _avancement(fiches, engins) -> list[dict]:
    """Pour chaque engin, ses parties du jour et leur état (vue chef d'agrès / chef de garde)."""
    par_engin = {}
    for f in fiches:
        par_engin.setdefault(f.engin_id, []).append(f)
    lignes = []
    for engin in [*engins, None]:
        parties = sorted(par_engin.get(engin.pk if engin else None, []), key=lambda f: (f.version.gabarit.nom, f.pk))
        if not parties:
            continue
        lignes.append(
            {
                "engin": engin,
                "parties": parties,
                "faites": sum(f.statut == Fiche.Statut.SIGNEE for f in parties),
                "total": len(parties),
                "retard": any(f.retard for f in parties),
            }
        )
    return lignes


@login_required
def a_faire(request):
    cis, centres = choisir_cis(request)
    aujourd_hui = timezone.localdate()
    services.planifier(aujourd_hui, cis)  # rejouable : complète si la tâche de nuit n'est pas passée
    agent = _agent(request)
    maintenant = timezone.now()
    fiches = (
        Fiche.objects.filter(cis=cis, prevue_le__range=(aujourd_hui - timedelta(days=1), aujourd_hui))
        .exclude(statut=Fiche.Statut.ANNULEE)
        .select_related("engin__type", "version__gabarit", "planification", "assignee_a__grade", "creneau__modele")
        .order_by("statut", "echeance")
    )
    fiches = [f for f in fiches if f.statut == Fiche.Statut.A_FAIRE or f.prevue_le == aujourd_hui]
    en_attente = set(services.en_attente_de_validation().filter(fiche__cis=cis).values_list("fiche_id", flat=True))
    services.reassigner_lot(fiches)  # la feuille de garde a pu changer depuis la création des fiches
    postes = services.postes_tenus(agent, {f.creneau_id for f in fiches if f.creneau_id})
    droits = {}
    for f in fiches:
        f.a_valider = f.statut == Fiche.Statut.A_FAIRE and f.pk in en_attente
        f.retard = f.en_retard(maintenant) and not f.a_valider
        f.a_moi = services.fiche_de_l_agent(f, agent, postes)
        f.droit = droit(request, f, droits) if f.statut == Fiche.Statut.A_FAIRE else None
        f.saisissable = bool(f.droit)
    a_faire = [f for f in fiches if f.statut == Fiche.Statut.A_FAIRE]
    de_garde = services.garde_de_l_agent(agent, cis.pk, maintenant)
    # Chef d'agrès (rôle ou poste tenu sur la garde) et chef de garde suivent chaque engin, partie par partie.
    voit_avancement = a_role(request.user, (*ROLES_SUIVI, Role.CHEF_AGRES), cis.pk) or any(
        fonction == Fonction.CHEF_AGRES for _, _, fonction in postes
    )
    engins = list(Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME).select_related("type"))
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "mes_fiches": [f for f in a_faire if f.a_moi],
        "avancement": _avancement(fiches, engins) if voit_avancement else [],
        "autres": [] if voit_avancement else [f for f in a_faire if not f.a_moi],
        "faites": [] if voit_avancement else [f for f in fiches if f.statut == Fiche.Statut.SIGNEE],
        "a_valider": len(en_attente) if a_role(request.user, (Role.CHEF_GARDE,), cis.pk) else 0,
        "de_garde": de_garde,
        "engins": [e for e in engins if peut_saisir(request, e, droits)] if de_garde else [],
        "compte": {
            "a_faire": len(a_faire),
            "retard": sum(f.retard for f in a_faire),
            "faites": sum(f.statut == Fiche.Statut.SIGNEE for f in fiches),
        },
        "a_precharger": [reverse("verifications:saisie", args=[f.uid]) for f in a_faire if f.saisissable],
    }
    return render(request, "verifications/a_faire.html", contexte)


# --- Saisie terrain (spec 10.3) -------------------------------------------------------------


@login_required
def choisir_engin(request):
    """« Faire une vérification » : les engins que l'agent peut vérifier maintenant (de garde et qualifié)."""
    cis, _centres = choisir_cis(request)
    agent = _agent(request)
    maintenant = timezone.now()
    de_garde = services.garde_de_l_agent(agent, cis.pk, maintenant) if agent else None
    possibles, autres = [], 0
    if de_garde:
        droits = {}
        fiches = {}
        for f in Fiche.objects.filter(
            cis=cis, statut=Fiche.Statut.A_FAIRE, prevue_le__lte=timezone.localdate(), engin__isnull=False
        ).select_related("engin__type"):
            fiches.setdefault(f.engin_id, []).append(f)
        for engin in Engin.objects.filter(cis=cis).exclude(statut=StatutEngin.REFORME).select_related("type"):
            if peut_saisir(request, engin, droits) or any(
                peut_saisir(request, f, droits) for f in fiches.get(engin.pk, [])
            ):
                engin.fiches_du_jour = fiches.get(engin.pk, [])
                possibles.append(engin)
            else:
                autres += 1
    return render(
        request,
        "verifications/choisir_engin.html",
        {"cis": cis, "agent": agent, "de_garde": de_garde, "engins": possibles, "autres": autres},
    )


def _rendre_saisie(request, *, fiche=None, engin=None, version=None):
    engin = fiche.engin if fiche else engin
    version = fiche.version if fiche else version
    attendus = fiche.attendus if fiche else services.attendus(version, engin)
    articles = Article.objects.in_bulk(
        [int(e["article"]) for e in version.elements() if e.get("type") == TypeElement.QUANTITE and e.get("article")]
    )
    sections = []
    for s in version.sections():
        elements = []
        for e in s.get("elements", []):
            element = dict(e)
            if e["type"] == TypeElement.QUANTITE:
                element["attendu"] = attendus.get(e["id"], e.get("attendu", 0))
                if e.get("article") and int(e["article"]) in articles:
                    element["unite"] = articles[int(e["article"])].unite
            elements.append(element)
        if elements:
            sections.append(
                {"id": s["id"], "titre": s["titre"], "elements": elements, "illustration": s.get("illustration")}
            )
    donnees = {
        "fiche": str(fiche.uid) if fiche else str(uuid.uuid4()),
        # Une vérification ponctuelle reçoit un identifiant neuf à chaque ouverture : son brouillon suit l'engin.
        "brouillon": str(fiche.uid) if fiche else f"engin-{engin.pk}-v{version.pk}",
        "centre": (fiche or engin).cis_id,
        "version": version.pk,
        "engin": engin.pk if engin else None,
        "titre": version.gabarit.nom,
        "sections": sections,
        "synchro": reverse("verifications:synchro"),
        "retour": reverse("verifications:a_faire") + f"?cis={(fiche or engin).cis_id}",
    }
    contexte = {
        "fiche": fiche,
        "engin": engin,
        "version": version,
        "donnees": donnees,
        "nb_elements": sum(len(s["elements"]) for s in sections),
    }
    return render(request, "verifications/saisie.html", contexte)


@login_required
def saisie(request, uid):
    fiche = get_object_or_404(
        Fiche.objects.select_related("engin__cis", "version__gabarit", "cis", "assignee_a"), uid=uid
    )
    if fiche.cis_id not in _cis_lisibles(request):
        refuser(request, "hors périmètre", fiche)
    if fiche.statut != Fiche.Statut.A_FAIRE or not peut_saisir(request, fiche):
        return redirect("verifications:fiche", uid=fiche.uid)  # lecture seule, avec le motif
    services.actualiser_version(fiche)
    return _rendre_saisie(request, fiche=fiche)


@login_required
def engin_direct(request, pk):
    """Accès direct par QR code : la fiche du moment, sinon une vérification ponctuelle."""
    engin = get_object_or_404(Engin.objects.select_related("cis__groupement", "type"), pk=pk)
    # Plusieurs parties à faire sur cet engin : d'abord celle du poste tenu par l'agent.
    candidates = services.fiches_du_moment(engin)
    agent = _agent(request)
    droits = {}
    fiche = next(
        (f for f in candidates if services.fiche_de_l_agent(f, agent) and peut_saisir(request, f, droits)), None
    ) or next((f for f in candidates if peut_saisir(request, f, droits)), None)
    if fiche is not None:
        services.actualiser_version(fiche)
        return _rendre_saisie(request, fiche=fiche)
    autorisation = droit(request, engin)
    if not autorisation:
        if engin.cis_id not in _cis_lisibles(request):
            refuser(request, "vérification non autorisée", engin)
        messages.error(request, f"Vérification du {engin} impossible. {autorisation.motif}")
        return redirect("materiel:engin", pk=engin.pk)
    gabarit = services.gabarit_pour(engin)
    if gabarit is None:
        messages.error(request, f"Aucune fiche de vérification publiée pour les {engin.type}.")
        return redirect("verifications:a_faire")
    version = gabarit.version_publiee()
    ponctuelle = Fiche(cis=engin.cis, engin=engin, version=version)
    autorisation = droit(request, ponctuelle)
    if not autorisation:
        messages.error(request, autorisation.motif)
        return redirect("materiel:engin", pk=engin.pk)
    return _rendre_saisie(request, engin=engin, version=version)


@login_required
@require_POST
def apres_intervention(request, pk):
    engin = get_object_or_404(Engin.objects.select_related("cis__groupement", "type"), pk=pk)
    autorisation = droit(request, engin)
    if not autorisation:
        if engin.cis_id not in _cis_lisibles(request):
            refuser(request, "vérification non autorisée", engin)
        messages.error(request, f"Vérification du {engin} impossible. {autorisation.motif}")
        return redirect("materiel:engin", pk=engin.pk)
    try:
        gabarit = services.gabarit_pour(engin, Periodicite.APRES_INTERVENTION)
        if gabarit is None:
            raise ValidationError("Aucun gabarit publié pour ce type d'engin.")
        ponctuelle = Fiche(cis=engin.cis, engin=engin, version=gabarit.version_publiee())
        autorisation = droit(request, ponctuelle)
        if not autorisation:
            raise ValidationError(autorisation.motif)
        fiche = services.fiche_ponctuelle(engin, gabarit=gabarit, par=request.user)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
        return redirect("materiel:engin", pk=engin.pk)
    return redirect("verifications:saisie", uid=fiche.uid)


@login_required
@require_POST
def synchro(request):
    """Réception d'une saisie (en ligne ou rejouée après une coupure). Idempotente.

    La saisie annonce le compte qui l'a signée (T40) : si la session a changé de main entre-temps, ou si
    l'annonce manque (page ouverte avant T40), rien n'est attribué ; l'appareil garde la fiche.
    """
    if request.headers.get(ENTETE_COMPTE) != compte_de(request.user):
        return JsonResponse({"erreur": "Cette saisie appartient à un autre compte."}, status=409)
    try:
        donnees = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"erreur": "Données illisibles."}, status=400)
    if not isinstance(donnees, dict):
        return JsonResponse({"erreur": "Données illisibles."}, status=400)
    try:
        resultat = services.synchroniser(donnees, request.user, peut_saisir=lambda objet: peut_saisir(request, objet))
    except ValidationError as erreur:
        return JsonResponse({"erreur": " ".join(erreur.messages)}, status=422)
    fiche = resultat.fiche
    return JsonResponse(
        {
            "etat": resultat.etat,
            "fiche": reverse("verifications:fiche", args=[fiche.uid]),
            "non_conformes": fiche.nb_non_conformes,
        }
    )


# --- Consultation ----------------------------------------------------------------------------


@login_required
def fiche(request, uid):
    fiche = get_object_or_404(
        Fiche.objects.select_related("engin", "version__gabarit", "cis", "auteur", "assignee_a"), uid=uid
    )
    if fiche.cis_id not in _cis_lisibles(request):
        refuser(request, "hors périmètre", fiche)
    autorisation = droit(request, fiche) if fiche.statut == Fiche.Statut.A_FAIRE else None
    if autorisation:
        return redirect("verifications:saisie", uid=fiche.uid)
    evaluation = services.evaluer(fiche.version, fiche.reponses, fiche.attendus)
    nok = {e["id"] for e in evaluation.non_conformes}
    photos = {p.element: p for p in fiche.photos.all()}
    sections = []
    for s in fiche.version.sections():
        lignes = []
        for e in s.get("elements", []):
            r = fiche.reponses.get(e["id"], {})
            lignes.append(
                {
                    "element": e,
                    "reponse": r,
                    "nok": e["id"] in nok,
                    "attendu": fiche.attendus.get(e["id"], e.get("attendu")),
                    "photo": photos.get(e["id"]),
                }
            )
        sections.append({"titre": s["titre"], "lignes": lignes})
    from kazern.materiel.models import Anomalie

    contexte = {
        "fiche": fiche,
        "sections": sections,
        "anomalies": Anomalie.objects.filter(
            origine=Anomalie.Origine.VERIFICATION, reference_origine__startswith=f"{fiche.uid}:"
        ),
        "conflits": [c for c in fiche.conflits.all() if c.motif == Conflit.Motif.DOUBLON],
        "attend_validation": fiche.conflits.filter(
            motif=Conflit.Motif.HORS_GARDE, statut=Conflit.Statut.A_ARBITRER
        ).first(),
        "validation": Conflit.objects.filter(fiche_creee=fiche, statut=Conflit.Statut.VALIDEE)
        .select_related("arbitre_par")
        .first(),
        "autorisation": autorisation,
    }
    return render(request, "verifications/fiche.html", contexte)


@login_required
def photo(request, pk):
    photo = get_object_or_404(PhotoFiche.objects.select_related("fiche"), pk=pk)
    if photo.fiche.cis_id not in _cis_lisibles(request):
        refuser(request, "hors périmètre", photo.fiche)
    return FileResponse(photo.image.open("rb"))


# --- Suivi et conflits (spec 10.5, 21.5) -------------------------------------------------------


@login_required
def suivi(request):
    cis, centres = choisir_cis(request, ROLES_SUIVI)
    periode = request.GET.get("periode") if request.GET.get("periode") in PERIODES else "semaine"
    fin = timezone.localdate()
    debut = fin - timedelta(days={"jour": 0, "semaine": 6, "mois": 29}[periode])
    lignes = services.suivi(cis, debut, fin)
    maintenant = timezone.now()
    retards = (
        Fiche.objects.filter(cis=cis, statut=Fiche.Statut.A_FAIRE, echeance__lt=maintenant, prevue_le__gte=debut)
        .select_related("engin", "version__gabarit", "assignee_a")
        .order_by("echeance")
    )
    total = {
        "attendues": sum(ligne.attendues for ligne in lignes),
        "realisees": sum(ligne.realisees for ligne in lignes),
        "en_retard": sum(ligne.en_retard for ligne in lignes),
        "non_conformes": sum(ligne.non_conformes for ligne in lignes),
    }
    total["taux"] = round(100 * total["realisees"] / total["attendues"]) if total["attendues"] else 100
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "lignes": lignes,
        "total": total,
        "retards": retards,
        "periode": periode,
        "periodes": PERIODES,
        "conflits": Conflit.objects.filter(fiche__cis=cis, statut=Conflit.Statut.A_ARBITRER).count(),
    }
    return render(request, "verifications/suivi.html", contexte)


def _preparer_controle(conflit, utilisateur, chef_de_garde: bool) -> None:
    """Ce que le chef de garde doit voir avant de valider une saisie reçue après la garde."""
    donnees, fiche = conflit.donnees, conflit.fiche
    reponses = donnees.get("reponses") or {}
    conflit.signee_le = services._instant(donnees.get("fin"))
    conflit.ecarts = [
        {
            "element": e,
            "ecart": services.ecart(e, reponses.get(e["id"], {}), fiche.attendus),
            "commentaire": reponses.get(e["id"], {}).get("commentaire", ""),
        }
        for e in services.evaluer(fiche.version, reponses, fiche.attendus).non_conformes
    ]
    photos = donnees.get("photos")
    conflit.photos = [
        p for p in (photos.values() if isinstance(photos, dict) else ()) if str(p).startswith("data:image/")
    ]
    conflit.decidable = chef_de_garde and conflit.auteur_id != utilisateur.pk


@login_required
def conflits(request):
    cis, centres = choisir_cis(request, ROLES_SUIVI)
    liste = list(
        Conflit.objects.filter(fiche__cis=cis)
        .select_related("fiche__engin", "fiche__version__gabarit", "fiche__auteur", "auteur", "arbitre_par")
        .order_by(Case(When(statut=Conflit.Statut.A_ARBITRER, then=0), default=1), "-recu_le")[:50]
    )
    chef_de_garde = a_role(request.user, (Role.CHEF_GARDE,), cis.pk)
    for c in liste:
        if c.motif == Conflit.Motif.HORS_GARDE:
            _preparer_controle(c, request.user, chef_de_garde)
    contexte = _onglets(request, cis) | {"centres": centres, "conflits": liste}
    return render(request, "verifications/conflits.html", contexte)


@login_required
@require_POST
def arbitrer(request, pk):
    conflit = get_object_or_404(Conflit.objects.select_related("fiche"), pk=pk)
    exiger(request, ROLES_SUIVI, conflit.fiche.cis_id, conflit)
    try:
        services.arbitrer(conflit, request.POST.get("decision", ""), request.user)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    else:
        messages.success(request, "Décision enregistrée.")
    return redirect(reverse("verifications:conflits") + f"?cis={conflit.fiche.cis_id}")


# --- Concepteur de gabarits (spec 10.1, 10.2) -------------------------------------------------


def _gabarits(cis):
    return Gabarit.objects.filter(Q(cis=cis) | Q(cis__isnull=True), sdis_id=cis.groupement.sdis_id)


@login_required
def gabarits(request):
    cis, centres = choisir_cis(request, ROLES_CONCEPTION)
    liste = _gabarits(cis).select_related("type_engin").prefetch_related("versions", "planifications")
    formulaire = forms.FormulaireGabarit(request.POST or None, sdis=cis.groupement.sdis)
    if request.method == "POST" and formulaire.is_valid():
        d = formulaire.cleaned_data
        gabarit = services.creer_gabarit(
            cis.groupement.sdis,
            d["nom"],
            type_engin=d["type_engin"],
            cis=cis,
            description=d["description"],
            fonction=d["fonction"],
        )
        services.ajouter_section(gabarit.brouillon(), "Contrôles extérieurs")
        return redirect("verifications:concepteur", pk=gabarit.pk)
    lignes = []
    for g in liste:
        versions = sorted(g.versions.all(), key=lambda v: -v.numero)
        publiee = next((v for v in versions if not v.brouillon), None)
        lignes.append(
            {
                "gabarit": g,
                "publiee": publiee,
                "brouillon": next((v for v in versions if v.brouillon), None),
                "nb_elements": len(publiee.elements()) if publiee else 0,
                "planifications": [p for p in g.planifications.all() if p.cis_id == cis.pk],
            }
        )
    contexte = _onglets(request, cis) | {"centres": centres, "lignes": lignes, "formulaire": formulaire}
    return render(request, "verifications/gabarits.html", contexte)


@login_required
def concepteur(request, pk):
    cis, centres = choisir_cis(request, ROLES_CONCEPTION)
    gabarit = get_object_or_404(_gabarits(cis).select_related("type_engin"), pk=pk)
    sdis = cis.groupement.sdis
    version = gabarit.brouillon() or gabarit.version_publiee()
    articles = Article.objects.in_bulk(
        [int(e["article"]) for e in version.elements() if e.get("type") == TypeElement.QUANTITE and e.get("article")]
    )
    sections = []
    for s in version.sections():
        elements = []
        for e in s.get("elements", []):
            initial = dict(e)
            elements.append(
                {
                    "e": e,
                    "article": articles.get(int(e["article"])) if e.get("article") else None,
                    "formulaire": forms.FormulaireElement(initial=initial, sdis=sdis, prefix=e["id"]),
                }
            )
        sections.append({"s": s, "elements": elements})
    contexte = _onglets(request, cis) | {
        "centres": centres,
        "gabarit": gabarit,
        "version": version,
        "sections": sections,
        "nouvel_element": forms.FormulaireElement(sdis=sdis, prefix="nouveau"),
        "versions": gabarit.versions.select_related("publiee_par"),
        "planifications": gabarit.planifications.filter(cis=cis).select_related("engin"),
        "formulaire_planif": forms.FormulairePlanification(gabarit=gabarit, cis=cis),
        "types": dict(forms.TYPES_CONCEPTEUR),
        "nb_fiches": Fiche.objects.filter(version__gabarit=gabarit).count(),
    }
    return render(request, "verifications/concepteur.html", contexte)


@login_required
@require_POST
def concepteur_action(request, pk):
    cis, _ = choisir_cis(request, ROLES_CONCEPTION)
    gabarit = get_object_or_404(_gabarits(cis), pk=pk)
    exiger(request, ROLES_CONCEPTION, gabarit.cis_id or cis.pk, gabarit)
    action = request.POST.get("action", "")
    section_id = request.POST.get("section", "")
    element_id = request.POST.get("element") or None
    ancre = ""
    try:
        if action == "planifier":
            formulaire = forms.FormulairePlanification(request.POST, gabarit=gabarit, cis=cis)
            if not formulaire.is_valid():
                raise ValidationError([e for errs in formulaire.errors.values() for e in errs])
            planif = formulaire.save(commit=False)
            planif.gabarit, planif.cis = gabarit, cis
            planif.save()
            messages.success(request, f"Planification ajoutée : {planif.get_periodicite_display().lower()}.")
            ancre = "#planifications"
        elif action == "basculer_planif":
            planif = get_object_or_404(Planification, pk=request.POST.get("planification"), gabarit=gabarit, cis=cis)
            Planification.objects.filter(pk=planif.pk).update(actif=not planif.actif)
            ancre = "#planifications"
        elif action == "publier":
            version = gabarit.brouillon()
            if version is None:
                raise ValidationError("Aucun brouillon à publier.")
            services.publier(version, request.user)
            messages.success(request, f"Version {version.numero} publiée. Les fiches déjà remplies ne changent pas.")
        else:
            version = services.brouillon_modifiable(gabarit)
            if action == "ajouter_section":
                section = services.ajouter_section(version, request.POST.get("titre", ""))
                ancre = f"#section-{section['id']}"
            elif action == "renommer_section":
                services.renommer_section(version, section_id, request.POST.get("titre", ""))
                ancre = f"#section-{section_id}"
            elif action == "enregistrer_element":
                prefixe = element_id or "nouveau"
                formulaire = forms.FormulaireElement(request.POST, sdis=cis.groupement.sdis, prefix=prefixe)
                if not formulaire.is_valid():
                    raise ValidationError([e for errs in formulaire.errors.values() for e in errs])
                element = services.enregistrer_element(version, section_id, formulaire.donnees(), element_id)
                ancre = f"#element-{element['id']}"
            elif action == "supprimer":
                services.supprimer(version, section_id, element_id)
                ancre = f"#section-{section_id}" if element_id else ""
            elif action in ("monter", "descendre"):
                services.deplacer(version, section_id, -1 if action == "monter" else 1, element_id)
                ancre = f"#element-{element_id}" if element_id else f"#section-{section_id}"
            else:
                raise ValidationError("Action inconnue.")
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    return redirect(reverse("verifications:concepteur", args=[gabarit.pk]) + f"?cis={cis.pk}{ancre}")
