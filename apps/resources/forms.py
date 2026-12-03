import re
from datetime import date, time

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from .models import (
    Resource,
    ResourceBookingRule,
    ResourceCategory,
    ResourceFeature,
    ResourceSchedule,
)

ICON_RE = re.compile(r"^[a-z0-9-]*$")
IMAGE_TYPES = {"JPEG", "PNG", "WEBP"}


def _icon(value):
    if not ICON_RE.match(value):
        raise ValidationError("Use a lowercase Lucide icon name, e.g. 'projector'.")
    return value


class CategoryForm(forms.ModelForm):
    class Meta:
        model = ResourceCategory
        fields = ("name", "slug", "description", "icon", "display_order", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["slug"].help_text = "Leave blank to generate from the name."

    def clean_icon(self):
        return _icon(self.cleaned_data["icon"])

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or slugify(self.data.get("name", ""))
        if not slug:
            raise ValidationError("Enter a name or slug.")
        clash = ResourceCategory.objects.filter(slug=slug).exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError("Another category already uses this slug.")
        return slug


class FeatureForm(forms.ModelForm):
    class Meta:
        model = ResourceFeature
        fields = ("name", "description", "icon", "is_active")

    def clean_icon(self):
        return _icon(self.cleaned_data["icon"])


class AttributesField(forms.CharField):
    """Descriptive attributes as 'Key: value' lines, stored as a flat JSON object."""

    widget = forms.Textarea(attrs={"rows": 4, "placeholder": "Seating layout: Theatre\nMicrophones: 4"})

    def prepare_value(self, value):
        if isinstance(value, dict):
            return "\n".join(f"{k}: {v}" for k, v in value.items())
        return value

    def clean(self, value):
        value = super().clean(value)
        out = {}
        for line in filter(None, (ln.strip() for ln in (value or "").splitlines())):
            key, sep, val = line.partition(":")
            if not sep or not key.strip():
                raise ValidationError(f"Use 'Key: value' on each line (got '{line[:40]}').")
            out[key.strip()[:60]] = val.strip()[:200]
        return out


class ResourceForm(forms.ModelForm):
    attributes = AttributesField(required=False, help_text="Descriptive only. One 'Key: value' per line.")
    coordinator_users = forms.ModelMultipleChoiceField(
        queryset=get_user_model().objects.none(), required=False, label="Coordinators"
    )

    class Meta:
        model = Resource
        fields = (
            "name", "code", "category", "booking_mode", "description", "location_name", "building",
            "floor", "room_number", "capacity", "image", "features", "attributes", "display_order",
            "is_active",
        )  # fmt: skip
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "features": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # New assignments need an active category; an existing one stays even if later deactivated.
        cats = ResourceCategory.objects.filter(is_active=True)
        if self.instance.pk:
            cats = ResourceCategory.objects.filter(is_active=True) | ResourceCategory.objects.filter(
                pk=self.instance.category_id
            )
        self.fields["category"].queryset = cats
        self.fields["features"].queryset = ResourceFeature.objects.filter(is_active=True)
        self.fields["coordinator_users"].queryset = get_user_model().objects.filter(is_active=True)
        if self.instance.pk:
            self.fields["coordinator_users"].initial = self.instance.coordinators.all()
            self.fields["booking_mode"].disabled = True  # existing bookings snapshot the mode

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()

    def clean_image(self):
        img = self.cleaned_data.get("image")
        if not img or not hasattr(img, "image"):  # unchanged / cleared
            return img
        if img.size > settings.MAX_IMAGE_UPLOAD_BYTES:
            raise ValidationError("Image must be 2 MB or smaller.")
        if img.image.format not in IMAGE_TYPES:
            raise ValidationError("Use a JPEG, PNG or WebP image.")
        return img


ALL_DAY = (time(0, 0), time(23, 59, 59))  # "open 24 hours" is stored as 00:00 to end of day


class ScheduleForm(forms.ModelForm):
    field_order = ("weekday", "all_day", "opens_at", "closes_at", "valid_from", "valid_until")
    all_day = forms.BooleanField(required=False, label="Open 24 hours")

    class Meta:
        model = ResourceSchedule
        fields = ("weekday", "opens_at", "closes_at", "valid_from", "valid_until")
        widgets = {
            "opens_at": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "closes_at": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "valid_from": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "valid_until": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["opens_at"].required = self.fields["closes_at"].required = False
        i = self.instance
        if i.pk and i.opens_at and i.closes_at and i.opens_at == ALL_DAY[0] and i.closes_at >= ALL_DAY[1]:
            self.initial["all_day"] = True

    def clean(self):
        data = super().clean()
        if data.get("all_day"):
            data["opens_at"], data["closes_at"] = ALL_DAY
        elif not self.errors and self.has_changed():
            for f in ("opens_at", "closes_at"):
                if not data.get(f):
                    self.add_error(f, "This field is required.")
        return data


class BaseScheduleFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        rows = [
            f.cleaned_data
            for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE") and not f.errors
        ]
        far = (date.min, date.max)
        for i, a in enumerate(rows):
            for b in rows[i + 1 :]:
                if a["weekday"] != b["weekday"]:
                    continue
                times = a["opens_at"] < b["closes_at"] and b["opens_at"] < a["closes_at"]
                a_from, a_to = a.get("valid_from") or far[0], a.get("valid_until") or far[1]
                b_from, b_to = b.get("valid_from") or far[0], b.get("valid_until") or far[1]
                if times and a_from <= b_to and b_from <= a_to:
                    day = ResourceSchedule.Weekday(a["weekday"]).label
                    raise ValidationError(f"Overlapping opening hours on {day}.")


ScheduleFormSet = forms.inlineformset_factory(
    Resource, ResourceSchedule, form=ScheduleForm, formset=BaseScheduleFormSet,
    extra=2, can_delete=True,
)  # fmt: skip


class RuleForm(forms.ModelForm):
    class Meta:
        model = ResourceBookingRule
        fields = [
            f.name
            for f in ResourceBookingRule._meta.get_fields()
            if f.name not in ("id", "resource", "created_at", "updated_at", "pending_holds_slot")
        ]
