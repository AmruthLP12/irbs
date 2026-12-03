import json

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from .models import HEX, BrandSettings
from .presets import COLOR_FIELDS, PRESETS

IMAGE_TYPES = {"JPEG", "PNG", "WEBP"}
MAX_FONT_BYTES = 1_500_000


class BrandSettingsForm(forms.ModelForm):
    class Meta:
        model = BrandSettings
        fields = (
            "brand_name", "slogan", "logo", "favicon", "login_message",
            "theme", "theme_mode", *COLOR_FIELDS,
            "heading_font", "body_font", "custom_font",
            "copyright_holder", "footer_text", "support_email",
        )  # fmt: skip
        widgets = {f: forms.TextInput(attrs={"type": "color"}) for f in COLOR_FIELDS}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Read by static/js/brand-admin.js: picking a theme fills every colour, the mode and the fonts.
        presets = {k: {**v["colors"], "theme_mode": v["mode"], "heading_font": v["heading_font"],
                       "body_font": v["body_font"]} for k, v in PRESETS.items()}  # fmt: skip
        self.fields["theme"].widget.attrs["data-presets"] = json.dumps(presets)

    def clean(self):
        c = super().clean()
        for f in COLOR_FIELDS:  # model validators run after clean(); check here for a friendly message
            if c.get(f):
                try:
                    HEX(c[f])
                except ValidationError as e:
                    self.add_error(f, e)
        uses_custom = "CUSTOM" in (c.get("heading_font"), c.get("body_font"))
        has_file = bool(c.get("custom_font")) and not self.data.get("custom_font-clear")
        if uses_custom and not has_file:
            self.add_error("custom_font", "Upload a font file to use 'My uploaded font'.")
        return c

    def _image(self, name, label):
        img = self.cleaned_data.get(name)
        if not img or not hasattr(img, "image"):  # unchanged or cleared
            return img
        if img.size > settings.MAX_IMAGE_UPLOAD_BYTES:
            raise ValidationError(f"The {label} must be 2 MB or smaller.")
        if img.image.format not in IMAGE_TYPES:
            raise ValidationError(f"Use a JPEG, PNG or WebP {label} (SVG is not accepted).")
        return img

    def clean_logo(self):
        return self._image("logo", "logo")

    def clean_favicon(self):
        return self._image("favicon", "favicon")

    def clean_custom_font(self):
        f = self.cleaned_data.get("custom_font")
        if not f or not hasattr(f, "read") or not hasattr(f, "size") or getattr(f, "_committed", False):
            return f
        if not f.name.lower().endswith(".woff2"):
            raise ValidationError("Upload a .woff2 font file.")
        if f.size > MAX_FONT_BYTES:
            raise ValidationError("The font file must be 1.5 MB or smaller.")
        head = f.read(4)
        f.seek(0)
        if head != b"wOF2":
            raise ValidationError("This does not look like a WOFF2 font file.")
        return f
