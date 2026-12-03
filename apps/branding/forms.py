from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from .colors import contrast
from .models import HEX, BrandSettings

IMAGE_TYPES = {"JPEG", "PNG", "WEBP"}
MAX_FONT_BYTES = 1_500_000
PAGE_BG = {"LIGHT": "#fcfcfa", "DARK": "#131c1f"}  # base-100 of the two themes
colour = lambda: forms.TextInput(attrs={"type": "color", "class": "vColorField"})  # noqa: E731


class BrandSettingsForm(forms.ModelForm):
    class Meta:
        model = BrandSettings
        fields = (
            "brand_name", "slogan", "logo", "favicon", "login_message", "theme_mode", "primary_color",
            "secondary_color", "accent_color", "heading_font", "body_font", "custom_font",
            "copyright_holder", "footer_text", "support_email",
        )  # fmt: skip
        widgets = {"primary_color": colour(), "secondary_color": colour(), "accent_color": colour()}

    def _image(self, name, label):
        img = self.cleaned_data.get(name)
        if not img or not hasattr(img, "image"):  # unchanged or cleared
            return img
        if img.size > settings.MAX_IMAGE_UPLOAD_BYTES:
            raise ValidationError(f"The {label} must be 2 MB or smaller.")
        if img.image.format not in IMAGE_TYPES:
            raise ValidationError(f"Use a JPEG, PNG or WebP {label} (SVG is not accepted).")
        return img

    def _hex(self, name):
        value = self.cleaned_data[name].strip()
        HEX(value)  # raises a friendly ValidationError
        return value

    def clean_primary_color(self):
        return self._hex("primary_color")

    def clean_secondary_color(self):
        return self._hex("secondary_color")

    def clean_accent_color(self):
        return self._hex("accent_color")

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

    def clean(self):
        c = super().clean()
        uses_custom = "CUSTOM" in (c.get("heading_font"), c.get("body_font"))
        has_file = bool(c.get("custom_font")) and not self.data.get("custom_font-clear")
        if uses_custom and not has_file:
            self.add_error("custom_font", "Upload a font file to use 'My uploaded font'.")
        mode = c.get("theme_mode")
        primary = c.get("primary_color")
        if mode and primary and contrast(primary, PAGE_BG[mode]) < 4.5:
            self.add_error(
                "primary_color",
                f"Too {'light' if mode == 'LIGHT' else 'dark'} to read as links and text on the "
                f"{mode.lower()} background (needs a 4.5:1 contrast). "
                f"Pick a {'darker' if mode == 'LIGHT' else 'lighter'} colour.",
            )
        return c
