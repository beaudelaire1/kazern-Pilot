from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Notification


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
