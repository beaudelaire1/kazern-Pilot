"""Vues du parc, de l'inventaire et des anomalies (spec 7.3, 9) : contrôle rôle + périmètre."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import choisir_cis, exiger, refuser

from . import arborescence, forms, services
from .arborescence import ROLES_ARBORESCENCE
from .models import Anomalie, EcheanceEngin, Emplacement, Engin, MaterielSerialise, Mouvement, StatutEngin

ROLES_DISPONIBILITE = (Role.CHEF_GARDE, Role.REFERENT_MATERIEL, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
ROLES_STOCK = (Role.REFERENT_MATERIEL, Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
ROLES_ATELIER = (Role.REFERENT_MATERIEL, Role.CHEF_CENTRE, Role.ADMINISTRATEUR)
COLONNES = [s for s in Anomalie.Statut if s != Anomalie.Statut.CLOTUREE]


def _lecture(request, cis_id, objet=None):
    """Lecture du parc : tout agent du CIS, ou un rôle sur ce CIS."""
    if cis_id not in cis_accessibles(request.user):
        refuser(request, "hors périmètre", objet)


def _contexte_onglets(request, cis):
    return {
        "cis": cis,
        "gestion_stock": a_role(request.user, ROLES_STOCK, cis.pk),
        "atelier": a_role(request.user, ROLES_ATELIER, cis.pk),
    }


@login_required
def parc(request):
    cis, centres = choisir_cis(request)
    aujourd_hui = timezone.localdate()
    engins = (
        Engin.objects.filter(cis=cis)
        .exclude(statut=StatutEngin.REFORME)
        .select_related("type")
        .annotate(
            anomalies_ouvertes=Count("anomalies", filter=~Q(anomalies__statut=Anomalie.Statut.CLOTUREE), distinct=True),
            echeances_proches=Count(
                "echeances", filter=Q(echeances__date__lte=aujourd_hui + timedelta(days=30)), distinct=True
            ),
        )
    )
    from kazern.verifications.models import Fiche

    fiches = {
        f.engin_id: f
        for f in Fiche.objects.filter(cis=cis, prevue_le=aujourd_hui, engin__isnull=False).order_by("-statut")
    }
    lots = services.lots_a_surveiller(Emplacement.objects.filter(cis=cis), aujourd_hui, horizon=30)
    cartes = [{"engin": e, "fiche": fiches.get(e.pk)} for e in engins]
    contexte = _contexte_onglets(request, cis) | {
        "centres": centres,
        "cartes": cartes,
        # Armement type des engins du centre (P10.3) : accès direct pour qui peut le modifier.
        "types_armement": sorted({e.type for e in engins}, key=lambda t: t.code)
        if a_role(request.user, ROLES_ARBORESCENCE, cis.pk)
        else [],
        "compte": {
            "en_service": sum(e.statut == StatutEngin.EN_SERVICE for e in engins),
            "hors_service": sum(e.statut != StatutEngin.EN_SERVICE for e in engins),
            "anomalies": Anomalie.objects.filter(cis=cis).exclude(statut=Anomalie.Statut.CLOTUREE).count(),
            "peremptions": len(lots),
        },
    }
    return render(request, "materiel/parc.html", contexte)


@login_required
@require_POST
def charger_fiches_armement(request):
    """RF-34 / T110 : charge les fiches d'armement type. N'ajoute que ce qui manque, ne modifie ni ne supprime."""
    from . import armement

    cis, _ = choisir_cis(request)
    exiger(request, ROLES_ARBORESCENCE, cis.pk, cis)
    try:
        bilan = armement.importer(cis.groupement.sdis, armement.lire_fichier(), par=request.user)
    except (OSError, ValueError, KeyError, ValidationError) as erreur:
        messages.error(request, f"Fiches d'armement non chargées : {erreur}")
    else:
        if bilan.emplacements or bilan.lignes or bilan.types_crees:
            messages.success(request, f"Fiches d'armement chargées : {bilan}.")
        else:
            messages.info(request, "Fiches d'armement déjà chargées : rien à ajouter.")
    return redirect(f"{reverse('materiel:parc')}?cis={cis.pk}#armement-types")


@login_required
def engin(request, pk):
    engin = get_object_or_404(Engin.objects.select_related("type", "cis__groupement"), pk=pk)
    _lecture(request, engin.cis_id, engin)
    from kazern.verifications.models import Fiche

    peut_decider = a_role(request.user, ROLES_DISPONIBILITE, engin.cis_id)
    formulaire = forms.FormulaireDisponibilite(
        initial={"statut": engin.statut, "motif": engin.motif_indisponibilite or engin.indisponibilite_proposee}
    )
    contexte = _contexte_onglets(request, engin.cis) | {
        "engin": engin,
        "peut_decider": peut_decider,
        "formulaire": formulaire,
        "echeances": engin.echeances.all(),
        "aujourd_hui": timezone.localdate(),
        "dotation": services.dotation(engin),
        "armement": arborescence.resume_armement(engin),
        "materiels": engin.materiels.select_related("article"),
        "anomalies": engin.anomalies.exclude(statut=Anomalie.Statut.CLOTUREE),
        "historique": engin.historique_disponibilite.select_related("declare_par")[:10],
        "fiches": Fiche.objects.filter(engin=engin).select_related("version__gabarit", "assignee_a")[:8],
    }
    return render(request, "materiel/engin.html", contexte)


@login_required
@require_POST
def disponibilite(request, pk):
    engin = get_object_or_404(Engin.objects.select_related("cis"), pk=pk)
    exiger(request, ROLES_DISPONIBILITE, engin.cis_id, engin)
    formulaire = forms.FormulaireDisponibilite(request.POST)
    if formulaire.is_valid():
        d = formulaire.cleaned_data
        try:
            services.changer_disponibilite(
                engin,
                d["statut"],
                motif=d["motif"],
                retour_prevu=d["retour_prevu"],
                par=request.user,
                systel_confirme=d["systel_confirme"],
            )
        except ValidationError as erreur:
            messages.error(request, " ".join(erreur.messages))
        else:
            rappel = "" if d["systel_confirme"] else " Pensez à le déclarer dans Systel."
            messages.success(request, f"{engin.indicatif} : {StatutEngin(d['statut']).label.lower()}.{rappel}")
    else:
        messages.error(request, " ".join(e for errs in formulaire.errors.values() for e in errs))
    return redirect("materiel:engin", pk=engin.pk)


@login_required
@require_POST
def ecarter_proposition(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    exiger(request, ROLES_DISPONIBILITE, engin.cis_id, engin)
    Engin.objects.filter(pk=engin.pk).update(indisponibilite_proposee="")
    messages.success(request, f"{engin.indicatif} reste en service. Les anomalies restent suivies.")
    return redirect("materiel:engin", pk=engin.pk)


@login_required
def stocks(request):
    cis, centres = choisir_cis(request)
    emplacements = list(Emplacement.objects.filter(cis=cis).select_related("engin"))
    _lecture(request, cis.pk)
    choisi = next((e for e in emplacements if str(e.pk) == request.GET.get("emplacement")), None)
    lignes = services.etat_des_stocks([choisi] if choisi else emplacements)
    contexte = _contexte_onglets(request, cis) | {
        "centres": centres,
        "emplacements": emplacements,
        "choisi": choisi,
        "lignes": lignes,
        "sous_seuil": sum(ligne.sous_seuil for ligne in lignes),
        "derniers": Mouvement.objects.filter(Q(source__cis=cis) | Q(destination__cis=cis))
        .select_related("article", "source", "destination", "par")
        .distinct()[:12],
    }
    return render(request, "materiel/stocks.html", contexte)


@login_required
def mouvement(request):
    cis, centres = choisir_cis(request, ROLES_STOCK)
    formulaire = forms.FormulaireMouvement(request.POST or None, cis=cis, initial=request.GET.dict())
    if request.method == "POST" and formulaire.is_valid():
        d = formulaire.cleaned_data
        try:
            services.enregistrer_mouvement(
                nature=d["nature"],
                article=d["article"],
                quantite=d["quantite"],
                source=d["source"],
                destination=d["destination"],
                peremption=d["peremption"],
                commentaire=d["commentaire"],
                par=request.user,
                uid=d["uid"],
            )
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, f"Mouvement enregistré : {d['quantite']} × {d['article']}.")
            return redirect(f"{request.path}?cis={cis.pk}")
    contexte = _contexte_onglets(request, cis) | {"centres": centres, "formulaire": formulaire}
    return render(request, "materiel/mouvement.html", contexte)


@login_required
def peremptions(request):
    cis, centres = choisir_cis(request)
    _lecture(request, cis.pk)
    lots = services.lots_a_surveiller(Emplacement.objects.filter(cis=cis).select_related("engin"))
    contexte = _contexte_onglets(request, cis) | {
        "centres": centres,
        "lots": lots,
        "perimes": sum(lot["jours"] < 0 for lot in lots),
        "sous_7": sum(0 <= lot["jours"] <= 7 for lot in lots),
        "sous_30": sum(7 < lot["jours"] <= 30 for lot in lots),
        "sous_60": sum(30 < lot["jours"] for lot in lots),
    }
    return render(request, "materiel/peremptions.html", contexte)


@login_required
def serialises(request):
    cis, centres = choisir_cis(request)
    _lecture(request, cis.pk)
    aujourd_hui = timezone.localdate()
    materiels = MaterielSerialise.objects.filter(cis=cis).select_related("article", "engin")
    echeances = EcheanceEngin.objects.filter(engin__cis=cis).select_related("engin")
    contexte = _contexte_onglets(request, cis) | {
        "centres": centres,
        "materiels": materiels,
        "echeances": echeances,
        "aujourd_hui": aujourd_hui,
    }
    return render(request, "materiel/serialises.html", contexte)


@login_required
def anomalies(request):
    cis, centres = choisir_cis(request)
    _lecture(request, cis.pk)
    toutes = Anomalie.objects.filter(cis=cis).select_related("engin")
    colonnes = [{"statut": s, "anomalies": [a for a in toutes if a.statut == s]} for s in COLONNES]
    contexte = _contexte_onglets(request, cis) | {
        "centres": centres,
        "colonnes": colonnes,
        "cloturees": toutes.filter(statut=Anomalie.Statut.CLOTUREE)[:10],
    }
    return render(request, "materiel/anomalies.html", contexte)


@login_required
def nouvelle_anomalie(request):
    cis, centres = choisir_cis(request)
    _lecture(request, cis.pk)
    formulaire = forms.FormulaireAnomalie(request.POST or None, cis=cis, initial={"engin": request.GET.get("engin")})
    if request.method == "POST" and formulaire.is_valid():
        d = formulaire.cleaned_data
        anomalie = services.creer_anomalie(
            cis,
            d["titre"],
            priorite=d["priorite"],
            description=d["description"],
            engin=d["engin"],
            par=request.user,
        )
        messages.success(request, "Anomalie enregistrée. Le référent matériel est prévenu.")
        return redirect("materiel:anomalie", pk=anomalie.pk)
    contexte = _contexte_onglets(request, cis) | {"centres": centres, "formulaire": formulaire}
    return render(request, "materiel/nouvelle_anomalie.html", contexte)


@login_required
def anomalie(request, pk):
    anomalie = get_object_or_404(Anomalie.objects.select_related("engin", "cis__groupement", "cree_par"), pk=pk)
    _lecture(request, anomalie.cis_id, anomalie)
    atelier = a_role(request.user, ROLES_ATELIER, anomalie.cis_id)
    formulaire = forms.FormulaireTransition(request.POST or None, anomalie=anomalie)
    if request.method == "POST":
        if not atelier:
            refuser(request, "suivi d'anomalie réservé", anomalie)
        if formulaire.is_valid():
            d = formulaire.cleaned_data
            try:
                services.changer_statut(
                    anomalie, d["vers"], par=request.user, commentaire=d["commentaire"], destinataire=d["destinataire"]
                )
            except ValidationError as erreur:
                formulaire.add_error(None, erreur)
            else:
                messages.success(request, f"Anomalie : {Anomalie.Statut(d['vers']).label.lower()}.")
                return redirect("materiel:anomalie", pk=anomalie.pk)
    fiche = None
    if anomalie.origine == Anomalie.Origine.VERIFICATION and anomalie.reference_origine:
        from kazern.verifications.models import Fiche

        fiche = Fiche.objects.filter(uid=anomalie.reference_origine.split(":")[0]).first()
    contexte = _contexte_onglets(request, anomalie.cis) | {
        "anomalie": anomalie,
        "formulaire": formulaire,
        "suivi": anomalie.suivi.select_related("par"),
        "fiche": fiche,
        "etapes": [(s, s.label) for s in Anomalie.Statut],
    }
    return render(request, "materiel/anomalie.html", contexte)
