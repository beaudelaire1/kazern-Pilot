"""Vues de la confirmation de présence (spec 5) : écran unique, lien signé, tableau de suivi."""

from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from kazern.comptes.perimetre import cis_accessibles
from kazern.core.temps import fuseau
from kazern.core.vues import refuser
from kazern.notifications.models import Notification

from . import confirmations, services
from .models import Confirmation
from .views import ROLES_VALIDATION_ECHANGE, _agent_connecte, _cis, _exiger


@login_required
def confirmation(request, pk):
    """Écran unique : la notification mène ici, deux boutons, aucune navigation nécessaire (spec 19.6)."""
    objet = get_object_or_404(
        Confirmation.objects.select_related("creneau__modele", "creneau__planning__cis", "engin", "poste", "agent"),
        pk=pk,
    )
    agent = _agent_connecte(request)
    if agent is None or objet.agent_id != agent.pk:
        refuser(request, "confirmation d'un autre agent", objet)
    Notification.objects.filter(destinataire=request.user, lien=request.path, lue_le__isnull=True).update(
        lue_le=timezone.now()
    )
    if request.method == "POST":
        try:
            confirmations.repondre(objet, request.POST.get("reponse") == "oui", request.POST.get("motif", ""))
            objet.refresh_from_db()
        except services.ErreurPlanning as erreur:
            messages.error(request, erreur.motifs[0][:1].upper() + erreur.motifs[0][1:])
        return redirect("planning:confirmation", pk=objet.pk)
    return render(
        request,
        "planning/confirmation.html",
        {"c": objet, "ouverte": objet.etat in ("attente", "non_confirmee") and objet.debut > timezone.now()},
    )


@never_cache
def confirmer_lien(request, jeton):
    """Lien reçu par SMS ou e-mail : page neutre, sans aucune donnée ; l'action exige un clic (POST).

    Un GET ne consomme rien (les aperçus de liens des messageries ne déclenchent pas la réponse).
    """
    lien = confirmations.verifier_jeton(jeton)
    if lien is None:
        return render(request, "planning/lien_invalide.html", status=410)
    if request.method == "POST":
        resultat = confirmations.utiliser_lien(jeton, request.POST.get("motif", ""))
        if resultat is None:
            return render(request, "planning/lien_invalide.html", status=410)
        return render(request, "planning/lien_fait.html", {"oui": lien.action == "oui"})
    return render(request, "planning/lien_confirmer.html", {"oui": lien.action == "oui"})


# La confirmation se joue de J-5 à J-1 : on suit les gardes jour par jour, pas à la semaine.
PERIODES_SUIVI = {"24": "Aujourd'hui et demain", "72": "3 prochains jours", "120": "5 prochains jours"}


@login_required
def suivi(request):
    if not cis_accessibles(request.user, ROLES_VALIDATION_ECHANGE):
        return redirect("planning:mes_gardes")  # un agent confirme depuis « Mes gardes »
    cis, centres = _cis(request, ROLES_VALIDATION_ECHANGE)
    _exiger(request, ROLES_VALIDATION_ECHANGE, cis.pk)
    periode = request.GET.get("periode", "120")
    if periode not in PERIODES_SUIVI:
        periode = "120"
    maintenant = timezone.now()
    debut = datetime.combine(timezone.localdate(), datetime.min.time(), tzinfo=fuseau())
    lignes = confirmations.suivi(cis, debut, maintenant + timedelta(hours=int(periode)))
    etats = [lg["confirmation"].etat if lg["confirmation"] else "a_venir" for lg in lignes]
    contexte = {
        "cis": cis,
        "centres": centres,
        "periode": periode,
        "periodes": PERIODES_SUIVI,
        "lignes": lignes,
        "compte": {
            "confirmees": etats.count("confirmee"),
            "attente": etats.count("attente"),
            "alertes": etats.count("refusee") + etats.count("non_confirmee"),
            "a_venir": etats.count("a_venir"),
            "remplacees": etats.count("remplacee"),
        },
        "maj": timezone.now(),
        "libelle_a_venir": f"Envoi automatique à J-{confirmations.delai_jours(cis, '', timezone.localdate())}",
        # Gardes ayant au moins un poste sans demande : bouton « Demander pour toute la garde ».
        "gardes_a_demander": _gardes_a_demander(lignes, maintenant),
    }
    gabarit = "planning/_suivi_lignes.html" if request.headers.get("HX-Request") else "planning/suivi.html"
    return render(request, gabarit, contexte)


def _gardes_a_demander(lignes, maintenant) -> list:
    gardes = {}
    for ligne in lignes:
        if ligne["confirmation"] is None and ligne["affectation"] is not None and ligne["debut"] > maintenant:
            gardes.setdefault(ligne["creneau"].pk, {"creneau": ligne["creneau"], "nombre": 0})["nombre"] += 1
    return list(gardes.values())


def _retour(request):
    retour = request.POST.get("retour", "")
    if not url_has_allowed_host_and_scheme(retour, {request.get_host()}):
        retour = reverse("confirmations:suivi")
    return redirect(retour)


@login_required
@require_POST
def demander(request, pk):
    """« Demander la confirmation » d'un poste pas encore demandé (chef de garde, chef de centre)."""
    from .models import AffectationGarde

    affectation = get_object_or_404(
        AffectationGarde.objects.select_related("creneau__planning__cis", "agent__utilisateur"), pk=pk
    )
    _exiger(request, ROLES_VALIDATION_ECHANGE, affectation.creneau.planning.cis_id, affectation)
    if confirmations.demander(affectation, request.user):
        messages.success(request, f"Demande de confirmation envoyée à {affectation.agent}.")
    else:
        messages.info(request, "Rien à demander : la garde a commencé ou la demande existe déjà.")
    return _retour(request)


@login_required
@require_POST
def demander_garde(request, pk):
    """Toutes les confirmations non demandées d'une garde, en une fois."""
    from .models import Creneau

    creneau = get_object_or_404(Creneau.objects.select_related("planning__cis", "modele"), pk=pk)
    _exiger(request, ROLES_VALIDATION_ECHANGE, creneau.planning.cis_id, creneau)
    nombre = confirmations.demander_pour_la_garde(creneau, request.user)
    if nombre:
        messages.success(
            request, f"{nombre} demande{'s' if nombre > 1 else ''} de confirmation envoyée{'s' if nombre > 1 else ''}."
        )
    else:
        messages.info(request, "Toutes les confirmations de cette garde sont déjà demandées.")
    return _retour(request)


@login_required
@require_POST
def relancer(request, pk):
    """Relance manuelle par le chef de garde (renvoie la demande à l'agent)."""
    objet = get_object_or_404(Confirmation.objects.select_related("creneau__planning__cis"), pk=pk)
    _exiger(request, ROLES_VALIDATION_ECHANGE, objet.creneau.planning.cis_id, objet)
    if objet.etat in (Confirmation.Etat.ATTENTE, Confirmation.Etat.NON_CONFIRMEE) and objet.debut > timezone.now():
        from kazern.notifications.models import Notification

        Notification.objects.filter(cle_unicite=f"confirmation:{objet.pk}:demande").update(cle_unicite="")
        confirmations._envoyer(objet, "demande")
        messages.success(request, f"Relance envoyée à {objet.agent}.")
    retour = request.POST.get("retour", "")
    if not url_has_allowed_host_and_scheme(retour, {request.get_host()}):
        retour = reverse("confirmations:suivi")
    return redirect(retour)
