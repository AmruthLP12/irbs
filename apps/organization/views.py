from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from .forms import DepartmentForm
from .models import Department

view_dept = permission_required("organization.view_department", raise_exception=True)
manage_org = permission_required("organization.manage_organization", raise_exception=True)


@login_required
@view_dept
def department_list(request):
    depts = Department.objects.annotate(n_users=Count("users"))
    return render(request, "organization/department_list.html", {"departments": depts})


def _form(request, instance=None):
    form = DepartmentForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        d = form.save()
        messages.success(request, f"Department {d.name} saved.")
        return redirect("department_list")
    title = f"Edit {instance.name}" if instance else "New department"
    return render(request, "organization/department_form.html", {"form": form, "title": title})


@login_required
@manage_org
def department_create(request):
    return _form(request)


@login_required
@manage_org
def department_edit(request, pk):
    return _form(request, get_object_or_404(Department, pk=pk))
