import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .canaux import cle_publique_vapid
from .forms import FormulairePreferences
from .models import AbonnementPush, Notification, Preferences
from .services import notifier


@login_required
def liste(request):
    notifications = request.user.notifications.all()[:100]
    return render(request, "notifications/liste.html", {"notifications": notifications})


@login_required
@require_POST
def ouvrir(request, pk):
    notification = get_object_or_404(Notification, pk=pk, destinataire=request.user)
    if notification.lue_le is None:
        notification.lue_le = timezone.now()
        notification.save(update_fields=["lue_le"])
    lien = notification.lien if url_has_allowed_host_and_scheme(notification.lien, {request.get_host()}) else ""
    return redirect(lien or "notifications:liste")


@login_required
@require_POST
def tout_marquer_lu(request):
    request.user.notifications.filter(lue_le__isnull=True).update(lue_le=timezone.now())
    return redirect("notifications:liste")


@login_required
def preferences(request):
    instance = Preferences.objects.filter(utilisateur=request.user).first() or Preferences(utilisateur=request.user)
    formulaire = FormulairePreferences(request.POST or None, instance=instance)
    if request.method == "POST" and formulaire.is_valid():
        formulaire.save()
        messages.success(request, "Préférences enregistrées.")
        return redirect("notifications:preferences")
    agent = getattr(request.user, "agent", None)
    return render(
        request,
        "notifications/preferences.html",
        {
            "formulaire": formulaire,
            "abonnements": request.user.abonnements_push.all(),
            "cle_vapid": cle_publique_vapid(),
            "telephone": bool(agent and agent.telephone),
        },
    )


@login_required
@require_POST
def abonner_push(request):
    try:
        donnees = json.loads(request.body)
        endpoint, cles = donnees["endpoint"], donnees["keys"]
        p256dh, auth = cles["p256dh"], cles["auth"]
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("abonnement invalide")
    if not str(endpoint).startswith("https://") or len(endpoint) > 600:
        return HttpResponseBadRequest("abonnement invalide")
    AbonnementPush.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "utilisateur": request.user,
            "p256dh": p256dh[:200],
            "auth": auth[:60],
            "agent_utilisateur": request.headers.get("User-Agent", "")[:200],
        },
    )
    return JsonResponse({"ok": True})


@login_required
@require_POST
def desabonner_push(request, pk):
    AbonnementPush.objects.filter(pk=pk, utilisateur=request.user).delete()
    messages.success(request, "Appareil retiré : il ne recevra plus de notifications push.")
    return redirect("notifications:preferences")


@login_required
@require_POST
def tester(request):
    notifier(
        [request.user], "Notification de test", "Si vous lisez ceci, vos notifications fonctionnent.", categorie="test"
    )
    messages.success(request, "Notification de test envoyée sur vos canaux actifs.")
    return redirect("notifications:preferences")
