from datetime import datetime, time
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.resources import services
from apps.resources.models import ResourceCategory

from . import selectors


def api_login_required(view):
    """JSON endpoints answer 401 instead of redirecting to the HTML login page."""

    @wraps(view)
    def wrapper(request, *a, **kw):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Authentication required."}, status=401)
        return view(request, *a, **kw)

    return wrapper


def _parse_dt(value):
    """ISO 8601 → aware datetime. Naive values are read in the institution timezone."""
    dt = datetime.fromisoformat(value)
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _ids(raw):
    ids = [p for p in (raw or "").split(",") if p]
    if not all(p.isdigit() for p in ids):
        raise ValueError("Invalid resource id list.")
    return [int(p) for p in ids]


def slot_range(resource):
    """(min, max) hour of the day to draw for this resource, from its weekly opening hours."""
    rows = list(resource.schedules.all())
    if not rows:
        return "00:00:00", "24:00:00"
    lo = min(s.opens_at for s in rows)
    hi = max(s.closes_at for s in rows)
    top = 24 if hi >= time(23, 59, 59) else hi.hour + (1 if hi.minute or hi.second else 0)
    return f"{lo.hour:02d}:00:00", f"{top:02d}:00:00"


@login_required
def calendar_page(request):
    """Pick one resource, then see its calendar and book it on this same page."""
    resources = selectors.calendar_resources(request.user)
    for r in resources:
        r.slot_min, r.slot_max = slot_range(r)
    return render(request, "bookings/calendar.html", {
        "categories": ResourceCategory.objects.filter(is_active=True),
        "resources": resources,
        "timezone": timezone.get_current_timezone_name(),
    })  # fmt: skip


@login_required
@require_GET
def calendar_side(request):
    """Side panel for the selected resource: opening hours, rules and the booking form."""
    from .forms import BookingForm
    from .views_bookings import _hours

    rid = request.GET.get("resource", "")
    resource = (
        next(iter(selectors.calendar_resources(request.user, ids=[int(rid)])), None)
        if rid.isdigit()
        else None
    )
    if resource is None:
        return JsonResponse({"error": "Resource not found."}, status=404)
    form = BookingForm(initial={"resource": resource.pk}, actor=request.user)
    return render(request, "bookings/_calendar_side.html", {
        "resource": resource, "form": form, "hours": _hours(resource), "partial": True,
    })  # fmt: skip


@require_GET
@api_login_required
def resources_json(request):
    try:
        ids = _ids(request.GET["ids"]) if "ids" in request.GET else None
        category = int(request.GET["category"]) if request.GET.get("category") else None
    except ValueError:
        return JsonResponse({"error": "Invalid parameters."}, status=400)
    rs = selectors.calendar_resources(request.user, category, ids)
    return JsonResponse([
        {"id": str(r.pk), "title": r.name,
         "extendedProps": {"code": r.code, "category": r.category.name}}
        for r in rs
    ], safe=False)  # fmt: skip


@require_GET
@api_login_required
def events_json(request):
    try:
        start, end = _parse_dt(request.GET["start"]), _parse_dt(request.GET["end"])
        ids = _ids(request.GET["resources"]) if request.GET.get("resources") else None
    except (KeyError, ValueError):
        return JsonResponse({"error": "Invalid parameters."}, status=400)
    if end <= start or (end - start).days > selectors.MAX_RANGE_DAYS:
        return JsonResponse({"error": "Invalid date range."}, status=400)
    resources = selectors.calendar_resources(request.user, ids=ids)
    return JsonResponse(selectors.calendar_events(request.user, resources, start, end), safe=False)


@require_GET
@api_login_required
def check_json(request):
    """Server-side verdict on a selected slot. Advisory until the booking engine
    (Phase 5) adds conflict checks and the final database guarantee."""
    try:
        rid = int(request.GET["resource"])
        start, end = _parse_dt(request.GET["start"]), _parse_dt(request.GET["end"])
    except (KeyError, ValueError):
        return JsonResponse({"error": "Invalid parameters."}, status=400)
    resource = next(iter(selectors.calendar_resources(request.user, ids=[rid])), None)
    if resource is None:
        return JsonResponse({"error": "Resource not found."}, status=404)
    errors = services.validate_interval(resource, start, end)
    return JsonResponse({
        "ok": not errors, "errors": errors, "resource": resource.name,
        "start": timezone.localtime(start).isoformat(), "end": timezone.localtime(end).isoformat(),
    })  # fmt: skip
