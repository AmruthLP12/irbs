from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class AppUserAdmin(UserAdmin):
    list_display = ("username", "name", "email", "department", "is_active", "last_login")
    list_filter = UserAdmin.list_filter + ("department",)
    fieldsets = UserAdmin.fieldsets + (
        (
            "Institution",
            {"fields": ("department", "employee_identifier", "phone_number", "display_name")},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Institution", {"fields": ("email", "department", "employee_identifier")}),
    )
