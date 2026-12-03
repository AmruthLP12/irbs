from django import forms
from django.contrib.auth.forms import SetPasswordMixin
from django.contrib.auth.models import Group

from .models import User
from .roles import PRIVILEGED_GROUPS


class ProfileForm(forms.ModelForm):
    """Self-service fields only. Department, groups and status are admin-managed."""

    class Meta:
        model = User
        fields = ("display_name", "first_name", "last_name", "email", "phone_number")


class _ManagedUserForm(forms.ModelForm):
    groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    BASE = (
        "username", "first_name", "last_name", "display_name", "email",
        "employee_identifier", "phone_number", "department", "groups", "is_active",
    )  # fmt: skip

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        qs = Group.objects.order_by("name")
        if not actor.is_superuser:  # no privilege escalation by user managers
            qs = qs.exclude(name__in=PRIVILEGED_GROUPS)
        self.fields["groups"].queryset = qs
        self.fields["department"].queryset = self.fields["department"].queryset.filter(
            is_active=True
        ) | self.fields["department"].queryset.filter(
            pk=getattr(self.instance, "department_id", None)
        )

    def clean_employee_identifier(self):
        return self.cleaned_data["employee_identifier"] or None  # keep NULLs unique-safe

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            self._save_groups(user)
        return user

    def _save_groups(self, user):
        # keep privileged groups a non-superuser actor could not see or change
        keep = user.groups.filter(name__in=PRIVILEGED_GROUPS) if not self.actor.is_superuser else []
        user.groups.set([*self.cleaned_data["groups"], *keep])


class UserCreateForm(SetPasswordMixin, _ManagedUserForm):
    password1, password2 = SetPasswordMixin.create_password_fields()

    class Meta:
        model = User
        fields = _ManagedUserForm.BASE

    def clean(self):
        data = super().clean()
        self.validate_passwords()
        return data

    def _post_clean(self):
        super()._post_clean()
        self.validate_password_for_user(self.instance)

    def save(self, commit=True):
        user = super().save(commit=False)
        self.set_password_and_save(user, commit=commit)
        if commit:
            self._save_groups(user)
        return user


class UserEditForm(_ManagedUserForm):
    class Meta:
        model = User
        fields = _ManagedUserForm.BASE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["groups"].initial = self.instance.groups.all()
        if self.instance == self.actor:  # cannot lock yourself out
            self.fields["is_active"].disabled = True
