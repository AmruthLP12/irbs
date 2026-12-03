"""Application roles = Django Groups. Later phases append their permissions here.

Resource-specific authority (coordinator assignments) is checked separately and
is never implied by group membership alone.
"""

from django.apps import apps
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission

NORMAL_USER = "Normal User"
COORDINATOR = "Resource Coordinator"
DEPT_ADMIN = "Department Administrator"
RESOURCE_ADMIN = "Resource Administrator"
SUPER_ADMIN = "Super Administrator"

# group -> "app_label.codename" list. "*" = every permission of the project apps.
ROLES = {
    NORMAL_USER: [],
    COORDINATOR: [],
    DEPT_ADMIN: ["organization.view_department", "accounts.view_user"],
    RESOURCE_ADMIN: ["organization.view_department"],
    SUPER_ADMIN: ["*"],
}
PRIVILEGED_GROUPS = {SUPER_ADMIN}  # only a superuser may assign these


def sync_roles(using="default", **kwargs):
    for cfg in apps.get_app_configs():
        if cfg.name.startswith("apps."):
            create_permissions(cfg, verbosity=0, using=using)
    project_labels = [c.label for c in apps.get_app_configs() if c.name.startswith("apps.")]
    for name, perms in ROLES.items():
        group, _ = Group.objects.using(using).get_or_create(name=name)
        if perms == ["*"]:
            qs = Permission.objects.using(using).filter(content_type__app_label__in=project_labels)
        else:
            labels = [p.split(".") for p in perms]
            qs = Permission.objects.using(using).none()
            for app, code in labels:
                qs = qs | Permission.objects.using(using).filter(
                    content_type__app_label=app, codename=code
                )
        # additive only: never strip permissions an administrator granted by hand
        group.permissions.add(*qs)
