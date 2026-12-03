from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from apps.organization.models import Department

from .forms import ProfileForm, UserCreateForm, UserEditForm
from .models import User
from .roles import PRIVILEGED_GROUPS
from .selectors import search_users

manage_users = permission_required("accounts.manage_users", raise_exception=True)


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form})


@login_required
@manage_users
def user_list(request):
    qs = search_users(
        request.GET.get("q", "").strip(), request.GET.get("department"), request.GET.get("active")
    )
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    ctx = {"page": page, "departments": Department.objects.all(), "params": request.GET}
    return render(request, "accounts/user_list.html", ctx)


@login_required
@manage_users
def user_create(request):
    form = UserCreateForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"User {user.username} created.")
        return redirect("user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "New user"})


@login_required
@manage_users
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    if not request.user.is_superuser and (
        target.is_superuser or target.groups.filter(name__in=PRIVILEGED_GROUPS).exists()
    ):
        raise PermissionDenied
    form = UserEditForm(request.POST or None, instance=target, actor=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"User {target.username} updated.")
        return redirect("user_list")
    ctx = {"form": form, "title": f"Edit {target.username}", "target": target}
    return render(request, "accounts/user_form.html", ctx)
