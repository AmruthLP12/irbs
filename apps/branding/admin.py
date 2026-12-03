from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse

from apps.audit import services as audit

from .forms import BrandSettingsForm
from .models import BrandSettings


@admin.register(BrandSettings)
class BrandSettingsAdmin(admin.ModelAdmin):
    """One settings page, no list, no add/delete. Every change is audited."""

    form = BrandSettingsForm
    fieldsets = [
        ("Identity", {"fields": ["brand_name", "slogan", "logo", "favicon", "login_message"]}),
        ("Colours and theme", {
            "fields": ["theme_mode", "primary_color", "secondary_color", "accent_color"],
            "description": "Text colours on buttons are chosen automatically for readability. "
                           "Leave a colour untouched to keep the built-in palette.",
        }),
        ("Fonts", {"fields": ["heading_font", "body_font", "custom_font"]}),
        ("Footer", {"fields": ["copyright_holder", "footer_text", "support_email"]}),
    ]  # fmt: skip

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = BrandSettings.load()
        return redirect(reverse("admin:branding_brandsettings_change", args=[obj.pk]))

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        fields = [f for f in form.changed_data if f not in ("custom_font", "logo", "favicon")]
        files = [f for f in form.changed_data if f in ("custom_font", "logo", "favicon")]
        audit.record(
            actor=request.user, action="branding.updated", obj=obj, summary="Branding changed",
            after={**{f: getattr(obj, f) for f in fields}, **{f: bool(getattr(obj, f)) for f in files}},
        )  # fmt: skip
