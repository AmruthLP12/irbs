from django.db.models import Q

from .models import User


def search_users(q="", department=None, active=None):
    qs = User.objects.select_related("department").prefetch_related("groups").order_by("username")
    if q:
        qs = qs.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            | Q(display_name__icontains=q) | Q(email__icontains=q)
            | Q(employee_identifier__icontains=q)
        )  # fmt: skip
    if department:
        qs = qs.filter(department_id=department)
    if active in ("0", "1"):
        qs = qs.filter(is_active=active == "1")
    return qs
