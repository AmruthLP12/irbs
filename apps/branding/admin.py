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
        ("Theme", {
            "fields": ["theme", "theme_mode"],
            "description": "Pick a theme to fill in every colour and font below, then change any of them.",
        }),
        ("Page colours", {"fields": ["base_200", "base_100", "base_300", "text_color", "neutral_color"]}),
        ("Brand colours", {"fields": ["primary_color", "secondary_color", "accent_color"]}),
        ("Status colours", {"fields": ["info_color", "success_color", "warning_color", "error_color"]}),
        ("Fonts", {"fields": ["heading_font", "body_font", "custom_font"]}),
        ("Footer", {"fields": ["copyright_holder", "footer_text", "support_email"]}),
    ]  # fmt: skip

    class Media:
        js = ["js/brand-admin.js"]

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
        self._advise(request, obj)
        audit.record(
            actor=request.user, action="branding.updated", obj=obj, summary="Branding changed",
            after={**{f: getattr(obj, f) for f in fields}, **{f: bool(getattr(obj, f)) for f in files}},
        )  # fmt: skip

    def _advise(self, request, obj):
        """Saving always works; a hard-to-read pairing only earns a friendly note."""
        from django.contrib import messages

        from .colors import contrast

        weak = [
            name for name, a, b in (
                ("text on cards", obj.text_color, obj.base_100),
                ("text on the page", obj.text_color, obj.base_200),
                ("primary colour on cards", obj.primary_color, obj.base_100),
            ) if contrast(a, b) < 3
        ]  # fmt: skip
        if weak:
            messages.warning(request, "Saved. These may be hard to read: " + ", ".join(weak) + ".")
