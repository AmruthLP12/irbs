from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import selectors, services
from .forms import CategoryForm, FeatureForm, ResourceForm, RuleForm, ScheduleFormSet
from .models import Resource, ResourceBookingRule, ResourceCategory, ResourceFeature

manage = permission_required("resources.manage_resource", raise_exception=True)


# --- directory & detail ----------------------------------------------------------------
@login_required
def directory(request):
    page = Paginator(selectors.directory(request.user, request.GET), 12).get_page(request.GET.get("page"))
    today = timezone.localdate()
    for r in page:
        r.today_hours = services.operating_hours_for(r, today)
    ctx = {
        "page": page,
        "params": request.GET,
        "categories": ResourceCategory.objects.filter(is_active=True),
        "can_manage": services.can_manage_resources(request.user),
    }
    template = "resources/_results.html" if request.headers.get("HX-Request") else "resources/directory.html"
    return render(request, template, ctx)


@login_required
def detail(request, pk):
    resource = get_object_or_404(selectors.visible_resources(request.user), pk=pk)
    today = timezone.localdate()
    schedules = list(resource.schedules.all())
    week = [
        (label, [(s.opens_at, s.closes_at) for s in schedules if s.weekday == value])
        for value, label in resource.schedules.model.Weekday.choices
    ]
    ctx = {
        "resource": resource,
        "rule": getattr(resource, "rule", None),
        "week": week,
        "today_hours": services.operating_hours_for(resource, today),
        "timezone": timezone.get_current_timezone_name(),
        "can_edit": services.can_manage_resources(request.user),
        "can_edit_schedule": services.can_edit_schedule(request.user, resource),
        "can_edit_rules": services.can_edit_rules(request.user, resource),
        "can_block": services.can_manage_blocks(request.user, resource),
    }
    if services.can_manage_resources(request.user) or services.is_coordinator(request.user, resource):
        ctx["coordinators"] = resource.coordinators.all()
    return render(request, "resources/detail.html", ctx)


# --- resource management ---------------------------------------------------------------
def _resource_form(request, instance=None):
    form = ResourceForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        resource = services.save_resource(actor=request.user, form=form)
        messages.success(request, f"{resource.name} saved.")
        return redirect("resource_detail", pk=resource.pk)
    title = f"Edit {instance.name}" if instance else "New resource"
    return render(
        request,
        "resources/resource_form.html",
        {"form": form, "title": title, "resource": instance},
    )


@login_required
@manage
def resource_create(request):
    return _resource_form(request)


@login_required
@manage
def resource_edit(request, pk):
    return _resource_form(request, get_object_or_404(Resource, pk=pk))


@login_required
def schedule_edit(request, pk):
    resource = get_object_or_404(selectors.visible_resources(request.user), pk=pk)
    if not services.can_edit_schedule(request.user, resource):
        raise PermissionDenied
    formset = ScheduleFormSet(request.POST or None, instance=resource)
    if request.method == "POST" and formset.is_valid():
        services.save_schedule(actor=request.user, resource=resource, formset=formset)
        messages.success(request, "Operating hours saved.")
        return redirect("resource_detail", pk=resource.pk)
    return render(request, "resources/schedule_form.html", {"formset": formset, "resource": resource})


@login_required
def rules_edit(request, pk):
    resource = get_object_or_404(selectors.visible_resources(request.user), pk=pk)
    if not services.can_edit_rules(request.user, resource):
        raise PermissionDenied
    rule, _ = ResourceBookingRule.objects.get_or_create(resource=resource)
    form = RuleForm(request.POST or None, instance=rule)
    if request.method == "POST" and form.is_valid():
        services.save_rules(actor=request.user, resource=resource, form=form)
        messages.success(request, "Booking rules saved.")
        return redirect("resource_detail", pk=resource.pk)
    return render(request, "resources/rules_form.html", {"form": form, "resource": resource})


# --- categories & features -------------------------------------------------------------
def _simple_crud(model, form_class, list_name, noun):
    def listing(request):
        return render(request, "resources/catalog_list.html", {
            "items": model.objects.all(), "noun": noun, "prefix": list_name,
        })  # fmt: skip

    def edit(request, pk=None):
        instance = get_object_or_404(model, pk=pk) if pk else None
        form = form_class(request.POST or None, instance=instance)
        if request.method == "POST" and form.is_valid():
            obj = form.save()
            messages.success(request, f"{obj.name} saved.")
            return redirect(f"{list_name}_list")
        title = f"Edit {instance.name}" if instance else f"New {noun}"
        return render(
            request,
            "resources/catalog_form.html",
            {"form": form, "title": title, "list_name": list_name},
        )

    return login_required(manage(listing)), login_required(manage(edit))


category_list, category_edit = _simple_crud(ResourceCategory, CategoryForm, "category", "category")
feature_list, feature_edit = _simple_crud(ResourceFeature, FeatureForm, "feature", "feature")
