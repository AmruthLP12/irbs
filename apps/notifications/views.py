from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification, NotificationPreference


@login_required
def notification_list(request):
    qs = Notification.objects.filter(recipient=request.user)
    only_unread = request.GET.get("unread") == "1"
    if only_unread:
        qs = qs.filter(is_read=False)
    pref = NotificationPreference.objects.filter(user=request.user).first()
    return render(request, "notifications/list.html", {
        "page": Paginator(qs, 20).get_page(request.GET.get("page")),
        "only_unread": only_unread, "params": {"unread": "1"} if only_unread else {},
        "email_enabled": pref.email_enabled if pref else True,
    })  # fmt: skip


@login_required
@require_POST
def open_notification(request, pk):
    """Mark read, then go to the target. The target view still checks access itself."""
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not n.is_read:
        n.is_read, n.read_at = True, timezone.now()
        n.save(update_fields=["is_read", "read_at"])
    return redirect(n.url or "notification_list")


@login_required
@require_POST
def read_all(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(
        is_read=True, read_at=timezone.now()
    )
    return redirect("notification_list")


@login_required
@require_POST
def preferences(request):
    NotificationPreference.objects.update_or_create(
        user=request.user, defaults={"email_enabled": request.POST.get("email_enabled") == "on"}
    )
    return redirect("notification_list")
