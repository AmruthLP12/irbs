from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.http import urlencode

from apps.audit import services as audit

from . import services
from .forms import ReportFilterForm, default_period


@login_required
@permission_required("bookings.view_reports", raise_exception=True)
def report(request):
    form = ReportFilterForm(request.GET if request.GET else default_period())
    ctx = {"form": form}
    if form.is_valid():
        c = form.cleaned_data
        data = services.build(
            request.user, start=c["start"], end=c["end"], category=c["category"] and c["category"].pk,
            resource=c["resource"], department=c["department"] and c["department"].pk,
        )  # fmt: skip
        export = request.GET.get("export")
        if export in ("bookings", "resources"):
            return _csv(request, export, c, data)
        params = {k: v for k, v in request.GET.items() if v and k not in ("page", "export")}
        params = params or {"start": c["start"].isoformat(), "end": c["end"].isoformat()}
        ctx |= {
            "data": data, "params": params, "export_query": urlencode(params),
            "page": Paginator(data["bookings"], 25).get_page(request.GET.get("page")),
        }  # fmt: skip
        ctx["all_resources"] = services.resources_in_scope(request.user).order_by("name")
    return render(request, "reports/report.html", ctx)


def _csv(request, kind, c, data):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="irbs-{kind}-{c["start"]}-{c["end"]}.csv"'
    (services.write_bookings_csv if kind == "bookings" else services.write_resources_csv)(response, data)
    audit.record(
        actor=request.user, action="report.exported", object_type="report", object_id=kind,
        summary=f"Exported {kind} CSV {c['start']} to {c['end']}",
        after={"rows": len(data["bookings"] if kind == "bookings" else data["resources"])},
    )  # fmt: skip
    return response
