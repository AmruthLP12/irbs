import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.accounts import roles
from apps.accounts.models import User
from apps.organization.models import Department

PW = "S3cure-pass-phrase!"


def make(username, *group_names, **kw):
    u = User.objects.create_user(username, f"{username}@example.org", PW, **kw)
    u.groups.set(Group.objects.filter(name__in=group_names))
    return u


@pytest.fixture
def manager(db):
    g = Group.objects.create(name="User Managers")
    g.permissions.add(
        *__import__(
            "django.contrib.auth.models", fromlist=["Permission"]
        ).Permission.objects.filter(codename__in=["manage_users", "view_user"])
    )
    u = make("mgr")
    u.groups.add(g)
    return u


def payload(**over):
    d = {
        "username": "bob",
        "first_name": "Bob",
        "last_name": "B",
        "display_name": "",
        "email": "bob@example.org",
        "employee_identifier": "",
        "phone_number": "",
        "department": "",
        "is_active": "on",
        "password1": PW,
        "password2": PW,
    }
    d.update(over)
    return d


def test_roles_seeded(db):
    assert set(Group.objects.values_list("name", flat=True)) >= {
        roles.NORMAL_USER,
        roles.COORDINATOR,
        roles.DEPT_ADMIN,
        roles.RESOURCE_ADMIN,
        roles.SUPER_ADMIN,
    }
    sa = Group.objects.get(name=roles.SUPER_ADMIN)
    assert sa.permissions.filter(codename="manage_users").exists()
    assert sa.permissions.filter(codename="manage_organization").exists()


def test_sync_is_idempotent_and_additive(db):
    g = Group.objects.get(name=roles.NORMAL_USER)
    from django.contrib.auth.models import Permission

    g.permissions.add(Permission.objects.get(codename="view_department"))
    roles.sync_roles()
    assert g.permissions.filter(codename="view_department").exists()


def test_normal_user_forbidden(client, db):
    client.force_login(make("plain", roles.NORMAL_USER))
    for name in ("user_list", "user_create"):
        assert client.get(reverse(name)).status_code == 403
    assert client.get(reverse("department_list")).status_code == 403
    assert client.post(reverse("department_create"), {"name": "X"}).status_code == 403


def test_anonymous_redirected(client, db):
    assert client.get(reverse("user_list")).status_code == 302


def test_manager_creates_user(client, manager):
    d = Department.objects.create(name="Optics")
    client.force_login(manager)
    grp = Group.objects.get(name=roles.NORMAL_USER)
    r = client.post(reverse("user_create"), payload(department=d.pk, groups=[grp.pk]))
    assert r.status_code == 302
    u = User.objects.get(username="bob")
    assert u.check_password(PW) and u.department == d and list(u.groups.all()) == [grp]
    assert not u.is_staff and not u.is_superuser


def test_weak_password_rejected(client, manager):
    client.force_login(manager)
    r = client.post(reverse("user_create"), payload(password1="123", password2="123"))
    assert r.status_code == 200 and not User.objects.filter(username="bob").exists()


def test_manager_cannot_assign_super_admin_group(client, manager):
    sa = Group.objects.get(name=roles.SUPER_ADMIN)
    client.force_login(manager)
    r = client.post(reverse("user_create"), payload(groups=[sa.pk]))
    assert r.status_code == 200 and not User.objects.filter(username="bob").exists()


def test_manager_cannot_set_staff_or_superuser(client, manager):
    client.force_login(manager)
    client.post(reverse("user_create"), payload(is_staff="on", is_superuser="on"))
    u = User.objects.get(username="bob")
    assert not u.is_staff and not u.is_superuser


def test_manager_cannot_edit_privileged_users(client, manager):
    root = User.objects.create_superuser("root", "r@example.org", PW)
    sa_user = make("sa", roles.SUPER_ADMIN)
    client.force_login(manager)
    assert client.get(reverse("user_edit", args=[root.pk])).status_code == 403
    assert client.get(reverse("user_edit", args=[sa_user.pk])).status_code == 403


def test_edit_preserves_privileged_group_for_superuser_edit_flow(client, db):
    root = User.objects.create_superuser("root", "r@example.org", PW)
    target = make("sa", roles.SUPER_ADMIN)
    client.force_login(root)
    sa = Group.objects.get(name=roles.SUPER_ADMIN)
    r = client.post(
        reverse("user_edit", args=[target.pk]),
        {"username": "sa", "email": "sa@example.org", "is_active": "on", "groups": [sa.pk]},
    )
    assert r.status_code == 302 and target.groups.filter(pk=sa.pk).exists()


def test_deactivate_user_blocks_login_and_self_lockout_prevented(client, manager, db):
    t = make("victim")
    client.force_login(manager)
    base = {"username": "victim", "email": "v@example.org"}
    assert (
        client.post(reverse("user_edit", args=[t.pk]), base).status_code == 302
    )  # is_active omitted
    t.refresh_from_db()
    assert not t.is_active
    # editing yourself cannot flip is_active
    client.post(
        reverse("user_edit", args=[manager.pk]), {"username": "mgr", "email": "m@example.org"}
    )
    manager.refresh_from_db()
    assert manager.is_active


def test_user_list_search_and_filter(client, manager):
    d = Department.objects.create(name="Optics")
    make("carol", department=d)
    make("dave")
    client.force_login(manager)
    r = client.get(reverse("user_list"), {"q": "carol"})
    assert [u.username for u in r.context["page"]] == ["carol"]
    r = client.get(reverse("user_list"), {"department": d.pk})
    assert [u.username for u in r.context["page"]] == ["carol"]


def test_department_manage_requires_permission(client, db):
    viewer = make("viewer", roles.DEPT_ADMIN)  # view only
    client.force_login(viewer)
    assert client.get(reverse("department_list")).status_code == 200
    assert client.get(reverse("department_create")).status_code == 403


def test_super_admin_group_manages_departments(client, db):
    u = make("boss", roles.SUPER_ADMIN)
    client.force_login(u)
    r = client.post(
        reverse("department_create"), {"name": "Physics", "code": "", "is_active": "on"}
    )
    assert r.status_code == 302
    d = Department.objects.get(name="Physics")
    assert d.code is None
    client.post(reverse("department_edit", args=[d.pk]), {"name": "Physics", "code": "PH"})
    d.refresh_from_db()
    assert d.code == "PH" and not d.is_active


def test_nav_is_role_aware(client, db):
    client.force_login(make("plain", roles.NORMAL_USER))
    html = client.get(reverse("dashboard")).content.decode()
    assert "Users" not in html and "Departments" not in html
    client.force_login(make("boss", roles.SUPER_ADMIN))
    html = client.get(reverse("dashboard")).content.decode()
    assert "Users" in html and "Departments" in html
