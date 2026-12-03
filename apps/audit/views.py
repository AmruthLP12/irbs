from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.shortcuts import render

from .models import AuditLog


@login_required
@permission_required("audit.view_auditlog", raise_exception=True)
def audit_list(request):
    qs = AuditLog.objects.select_related("actor")
    p = request.GET
    if p.get("action"):
        qs = qs.filter(action__startswith=p["action"])
    if p.get("object_type"):
        qs = qs.filter(object_type=p["object_type"])
    if p.get("object_id"):
        qs = qs.filter(object_id=p["object_id"])
    if p.get("actor", "").strip():
        qs = qs.filter(actor__username__icontains=p["actor"].strip())
    if p.get("override") == "1":
        qs = qs.filter(is_override=True)
    page = Paginator(qs, 30).get_page(p.get("page"))
    types = AuditLog.objects.order_by().values_list("object_type", flat=True).distinct()
    return render(request, "audit/list.html", {"page": page, "params": p, "types": sorted(types)})
