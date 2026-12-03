from django.db.models import Prefetch, Q

from .models import Resource, ResourceSchedule
from .services import can_manage_resources

SORTS = {"name": "name", "category": "category__name", "location": "building"}


def visible_resources(user):
    qs = Resource.objects.select_related("category")
    if can_manage_resources(user):
        return qs
    return qs.filter(Q(is_active=True) | Q(coordinator_links__user=user)).distinct()


def directory(user, params):
    """Filtered, sorted resource list for the directory page."""
    qs = visible_resources(user).prefetch_related(
        "features", Prefetch("schedules", ResourceSchedule.objects.all())
    )
    if q := params.get("q", "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(description__icontains=q))
    if params.get("category", "").isdigit():
        qs = qs.filter(category_id=params["category"])
    if loc := params.get("location", "").strip():
        qs = qs.filter(Q(building__icontains=loc) | Q(location_name__icontains=loc))
    if params.get("capacity", "").isdigit():
        qs = qs.filter(capacity__gte=int(params["capacity"]))
    status = params.get("status", "active")
    if status == "inactive":
        qs = qs.filter(is_active=False)
    elif status != "all" or not can_manage_resources(user):
        qs = qs.filter(is_active=True)
    return qs.order_by(SORTS.get(params.get("sort"), "display_order"), "name")
