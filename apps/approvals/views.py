from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.bookings.exceptions import BookingError
from apps.bookings.models import Booking
from apps.bookings.services import check_availability
from apps.resources.services import validate_interval

from . import services
from .models import BookingApproval

approver_only = permission_required("approvals.approve_booking", raise_exception=True)


def _annotate(b):
    """Why a request may not be approvable right now (advisory; approval re-checks under lock)."""
    problems = validate_interval(b.resource, b.start_at, b.end_at, lead_time=False)
    clash_b, clash_bl = check_availability(b.resource, b.start_at, b.end_at, exclude_booking=b)
    if clash_b:
        problems.append("Overlaps a confirmed booking.")
    if clash_bl:
        problems.append("Overlaps a resource block.")
    b.problems = problems
    return b


@login_required
@approver_only
def inbox(request):
    qs = services.pending_queryset(request.user).order_by("start_at")
    if request.GET.get("resource", "").isdigit():
        qs = qs.filter(resource_id=request.GET["resource"])
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    for b in page:
        _annotate(b)
    return render(request, "approvals/inbox.html", {"page": page, "params": request.GET})


def _decide(request, reference, action):
    booking = get_object_or_404(Booking.objects.select_related("resource", "requester"), reference=reference)
    if not services.can_approve(request.user, booking):
        raise PermissionDenied
    outcome = {"booking": booking, "ok": False, "errors": []}
    try:
        if action == "approve":
            booking = services.approve_booking(
                actor=request.user, booking=booking, comment=request.POST.get("comment", "")
            )
        else:
            booking = services.reject_booking(
                actor=request.user, booking=booking, reason=request.POST.get("reason", "")
            )
        outcome.update(ok=True, booking=booking)
    except BookingError as e:
        outcome["errors"] = e.messages
        booking.refresh_from_db()
        outcome["booking"] = booking
    if request.headers.get("HX-Request"):
        return render(request, "approvals/_row_result.html", outcome)
    for m in outcome["errors"]:
        messages.error(request, m)
    if outcome["ok"]:
        messages.success(request, f"Request {outcome['booking'].get_status_display().lower()}.")
    return redirect("approval_inbox")


@login_required
@require_POST
def approve(request, reference):
    return _decide(request, reference, "approve")


@login_required
@require_POST
def reject(request, reference):
    return _decide(request, reference, "reject")


@login_required
@approver_only
def history(request):
    qs = BookingApproval.objects.select_related("booking__resource", "booking__requester", "approver")
    if not request.user.has_perm("bookings.manage_any_booking"):
        qs = qs.filter(Q(booking__resource__coordinator_links__user=request.user) | Q(approver=request.user))
    page = Paginator(qs.distinct(), 25).get_page(request.GET.get("page"))
    return render(request, "approvals/history.html", {"page": page, "params": {}})
