from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.resources import services as resource_services
from apps.resources.selectors import visible_resources

from . import services
from .exceptions import BookingError
from .forms import BlockForm, BookingForm, CancelForm
from .models import Booking, ResourceBlock

S = Booking.Status
TABS = {
    "upcoming": lambda qs, now: qs.filter(status=S.CONFIRMED, end_at__gt=now).order_by("start_at"),
    "pending": lambda qs, now: qs.filter(status=S.PENDING).order_by("start_at"),
    "past": lambda qs, now: qs.filter(Q(status=S.COMPLETED) | Q(status=S.CONFIRMED, end_at__lte=now)),
    "cancelled": lambda qs, now: qs.filter(status__in=[S.CANCELLED, S.REJECTED]),
}


def _local_input(value):
    """ISO string from the calendar → value for a datetime-local input (institution time)."""
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return ""
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime("%Y-%m-%dT%H:%M")


def _fail(form, e):
    for m in e.messages:
        form.add_error(None, m)


def _get_booking(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("resource", "requester", "beneficiary"),
                                reference=reference)  # fmt: skip
    if not services.can_view_booking(request.user, booking):
        raise PermissionDenied
    return booking


@login_required
def my_bookings(request):
    tab = request.GET.get("tab") if request.GET.get("tab") in TABS else "upcoming"
    mine = Booking.objects.filter(Q(requester=request.user) | Q(beneficiary=request.user)).select_related(
        "resource"
    )
    page = Paginator(TABS[tab](mine, timezone.now()), 15).get_page(request.GET.get("page"))
    counts = {k: f(mine, timezone.now()).count() for k, f in TABS.items()}
    ctx = {"page": page, "tab": tab, "counts": counts, "params": {"tab": tab}}
    return render(request, "bookings/my_bookings.html", ctx)


@login_required
def booking_create(request):
    initial = {}
    if request.method == "GET":
        initial = {
            "resource": request.GET.get("resource"),
            "start": _local_input(request.GET.get("start")),
            "end": _local_input(request.GET.get("end")),
        }
    form = BookingForm(request.POST or None, initial=initial, actor=request.user)
    partial = request.headers.get("HX-Request") == "true"
    done = None
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            made = _create(request.user, c, form)
        except BookingError as e:
            _fail(form, e)
        else:
            done = made
            if not partial:
                if len(made) == 1:
                    messages.success(request, _done_message(made))
                    return redirect("booking_detail", reference=made[0].reference)
                messages.success(request, _done_message(made))
                return redirect("my_bookings")
    resource = None
    rid = form["resource"].value()
    if str(rid or "").isdigit():
        resource = visible_resources(request.user).filter(pk=rid).first()
    ctx = {"form": form, "title": "Book a resource", "resource": resource, "partial": partial, "done": done,
           "done_message": _done_message(done) if done else "", "hours": _hours(resource)}  # fmt: skip
    if partial:
        response = render(request, "bookings/_booking_panel.html", ctx)
        if done:
            response["HX-Trigger"] = "booking-created"
        return response
    return render(request, "bookings/booking_form.html", ctx)


def _create(actor, c, form):
    kw = {"actor": actor, "resource": c["resource"], "data": form.booking_data,
          "beneficiary": c.get("beneficiary"), "on_behalf_reason": c.get("on_behalf_reason", "")}  # fmt: skip
    if c.get("repeat_until") or c.get("whole_day"):
        start = timezone.localtime(c["start"])
        end = timezone.localtime(c["end"]) if c.get("end") else None
        return services.create_booking_series(
            first_day=start.date(), last_day=c.get("repeat_until") or start.date(), start_time=start.time(),
            end_time=end.time() if end else None, whole_day=c.get("whole_day", False), **kw,
        )  # fmt: skip
    return [services.create_booking(start=c["start"], end=c["end"], **kw)]


def _done_message(made):
    n = len(made)
    if made[0].status == S.CONFIRMED:
        return "Booking confirmed." if n == 1 else f"{n} days booked and confirmed."
    if n == 1:
        return "Request submitted. You will see its status here once reviewed."
    return f"Request submitted for {n} days. You will see its status here once reviewed."


def _hours(resource):
    """Weekly opening hours as [(day, text)] for display next to a booking form."""
    if resource is None:
        return []
    days = {}
    for sch in resource.schedules.all():
        if sch.valid_from or sch.valid_until:
            continue
        t = (
            "24 hours"
            if sch.closes_at.second == 59 and sch.opens_at.hour == 0 and sch.opens_at.minute == 0
            else f"{sch.opens_at:%H:%M}–{sch.closes_at:%H:%M}"
        )
        days.setdefault(sch.weekday, []).append(t)
    return [(label, ", ".join(days.get(i, [])) or "Closed") for i, label in enumerate(
        ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])]  # fmt: skip


@login_required
def booking_detail(request, reference):
    booking = _get_booking(request, reference)
    ctx = {
        "booking": booking,
        "history": booking.history.select_related("actor"),
        "approvals": booking.approvals.select_related("approver"),
        "can_edit": booking.status in (S.PENDING, S.CONFIRMED)
        and (services.can_manage_booking(request.user, booking)
             or (request.user.pk in (booking.requester_id, booking.beneficiary_id)
                 and booking.start_at > timezone.now())),
        "can_cancel": booking.status in (S.PENDING, S.CONFIRMED),
        "cancel_form": CancelForm(),
    }  # fmt: skip
    return render(request, "bookings/booking_detail.html", ctx)


@login_required
def booking_edit(request, reference):
    booking = _get_booking(request, reference)
    initial = {
        "resource": booking.resource_id, "start": timezone.localtime(booking.start_at),
        "end": timezone.localtime(booking.end_at), "title": booking.title, "purpose": booking.purpose,
        "participant_count": booking.participant_count, "department": booking.department_id,
        "contact_name": booking.contact_name, "contact_email": booking.contact_email,
        "notes": booking.notes,
    }  # fmt: skip
    data = None
    if request.method == "POST":
        data = request.POST.copy()
        data["resource"] = booking.resource_id  # the resource cannot be changed by editing
    form = BookingForm(data, initial=initial, actor=request.user, lock_resource=True)
    form.fields["resource"].queryset = visible_resources(request.user)  # even if since deactivated
    form.fields.pop("beneficiary", None)
    form.fields.pop("on_behalf_reason", None)
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            services.update_booking(actor=request.user, booking=booking, start=c["start"],
                                    end=c["end"], data=form.booking_data)  # fmt: skip
        except BookingError as e:
            _fail(form, e)
        else:
            messages.success(request, "Booking updated.")
            return redirect("booking_detail", reference=booking.reference)
    ctx = {"form": form, "title": "Edit booking", "resource": booking.resource, "booking": booking}
    return render(request, "bookings/booking_form.html", ctx)


@login_required
@require_POST
def booking_cancel(request, reference):
    booking = _get_booking(request, reference)
    form = CancelForm(request.POST)
    reason = form.cleaned_data["reason"] if form.is_valid() else ""
    try:
        services.cancel_booking(actor=request.user, booking=booking, reason=reason)
    except BookingError as e:
        for m in e.messages:
            messages.error(request, m)
    else:
        messages.success(request, "Booking cancelled.")
    return redirect("booking_detail", reference=booking.reference)


# --- resource blocks -------------------------------------------------------------------------
@login_required
def resource_blocks(request, pk):
    resource = get_object_or_404(visible_resources(request.user), pk=pk)
    if not services.can_manage_blocks(request.user, resource):
        raise PermissionDenied
    form = BlockForm(request.POST or None)
    conflicts = []
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            services.create_resource_block(
                actor=request.user, resource=resource, start=c["start"], end=c["end"],
                reason=c["reason"], block_type=c["block_type"],
                cancel_conflicting_bookings=c["cancel_conflicting"],
            )  # fmt: skip
        except BookingError as e:
            _fail(form, e)
            conflicts = getattr(e, "bookings", [])
        else:
            messages.success(request, "Block created.")
            return redirect("resource_blocks", pk=resource.pk)
    blocks = ResourceBlock.objects.filter(resource=resource, is_active=True, end_at__gt=timezone.now())
    ctx = {"resource": resource, "form": form, "blocks": blocks, "conflicts": conflicts}
    return render(request, "bookings/blocks.html", ctx)


@login_required
@require_POST
def block_remove(request, pk):
    block = get_object_or_404(ResourceBlock.objects.select_related("resource"), pk=pk)
    if not resource_services.can_view_resource(request.user, block.resource):
        raise PermissionDenied
    services.deactivate_resource_block(actor=request.user, block=block)
    messages.success(request, "Block removed.")
    return redirect("resource_blocks", pk=block.resource_id)
