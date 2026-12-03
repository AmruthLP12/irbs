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

# group -> "app_label.codename" list. "*" = every project permission; "app.*" = every one of an app.
ROLES = {
    NORMAL_USER: [],
    COORDINATOR: [
        "resources.manage_resource_schedule",
        "resources.manage_resource_rules",
        "bookings.manage_resource_blocks",
        "approvals.approve_booking",
        "bookings.view_reports",  # limited to the resources they coordinate
    ],
    DEPT_ADMIN: ["organization.view_department", "accounts.view_user"],
    RESOURCE_ADMIN: [
        "organization.view_department",
        "resources.*",
        "bookings.*",
        "approvals.*",
        "audit.view_auditlog",
    ],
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
            qs = Permission.objects.using(using).none()
            for app, code in (p.split(".") for p in perms):
                f = {"content_type__app_label": app}
                if code != "*":
                    f["codename"] = code
                qs = qs | Permission.objects.using(using).filter(**f)
        # additive only: never strip permissions an administrator granted by hand
        group.permissions.add(*qs)
