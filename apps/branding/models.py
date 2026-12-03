import uuid
from pathlib import Path

from django.core.validators import RegexValidator
from django.db import models

from .presets import DEFAULT as D
from .presets import THEME_CHOICES

HEX = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a colour like #005455.")

# Safe font stacks: nothing is fetched from the internet (the Content-Security-Policy forbids it).
FONT_STACKS = {
    "SYSTEM": 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    "HUMANIST": 'Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", sans-serif',
    "GEOMETRIC": 'Avenir, Montserrat, Corbel, "URW Gothic", "Source Sans Pro", sans-serif',
    "SERIF": 'ui-serif, Georgia, Cambria, "Times New Roman", serif',
    "OLDSTYLE": '"Iowan Old Style", "Palatino Linotype", "URW Palladio L", P052, serif',
    "MONO": 'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, Consolas, monospace',
    "CUSTOM": '"BrandCustom", system-ui, sans-serif',
}
FONT_CHOICES = [
    ("SYSTEM", "System sans-serif"), ("HUMANIST", "Humanist sans-serif"),
    ("GEOMETRIC", "Geometric sans-serif"),
    ("SERIF", "Classic serif"), ("OLDSTYLE", "Old-style serif"), ("MONO", "Monospace"),
    ("CUSTOM", "My uploaded font"),
]  # fmt: skip


def brand_upload_path(instance, filename):
    """Never trust the uploaded filename."""
    return f"brand/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class BrandSettings(models.Model):
    """The one row of institution branding. Edited only through the admin site."""

    class Mode(models.TextChoices):
        LIGHT = "LIGHT", "Light"
        DARK = "DARK", "Dark"

    brand_name = models.CharField(max_length=60, default="IRBS")
    slogan = models.CharField(max_length=120, blank=True, default="Institutional Resource Booking")
    logo = models.ImageField(
        upload_to=brand_upload_path, blank=True, help_text="PNG, JPEG or WebP, up to 2 MB."
    )
    favicon = models.ImageField(
        upload_to=brand_upload_path, blank=True, help_text="Small square PNG, up to 2 MB."
    )
    login_message = models.CharField(
        max_length=200, blank=True, help_text="Short welcome line shown above the sign-in form."
    )

    theme = models.CharField(
        max_length=12,
        choices=THEME_CHOICES,
        default="IRBS_LIGHT",
        help_text="Choosing a theme fills in every colour and font below. You can then change any of them.",
    )
    theme_mode = models.CharField(
        max_length=5,
        choices=Mode,
        default=Mode.LIGHT,
        help_text="Light or dark page style (set by the theme).",
    )
    base_100 = models.CharField("Card background", max_length=7, default=D["base_100"], validators=[HEX])
    base_200 = models.CharField("Page background", max_length=7, default=D["base_200"], validators=[HEX])
    base_300 = models.CharField("Borders and dividers", max_length=7, default=D["base_300"], validators=[HEX])
    text_color = models.CharField("Text", max_length=7, default=D["text_color"], validators=[HEX])
    neutral_color = models.CharField(
        "Sidebar and dark areas", max_length=7, default=D["neutral_color"], validators=[HEX]
    )
    primary_color = models.CharField(
        "Primary (buttons, links)", max_length=7, default=D["primary_color"], validators=[HEX]
    )
    secondary_color = models.CharField(
        "Secondary", max_length=7, default=D["secondary_color"], validators=[HEX]
    )
    accent_color = models.CharField("Accent", max_length=7, default=D["accent_color"], validators=[HEX])
    info_color = models.CharField("Information", max_length=7, default=D["info_color"], validators=[HEX])
    success_color = models.CharField("Success", max_length=7, default=D["success_color"], validators=[HEX])
    warning_color = models.CharField("Warning", max_length=7, default=D["warning_color"], validators=[HEX])
    error_color = models.CharField("Error", max_length=7, default=D["error_color"], validators=[HEX])
    heading_font = models.CharField(max_length=10, choices=FONT_CHOICES, default="SERIF")
    body_font = models.CharField(max_length=10, choices=FONT_CHOICES, default="SYSTEM")
    custom_font = models.FileField(
        upload_to=brand_upload_path,
        blank=True,
        help_text="A .woff2 font file, up to 1.5 MB. Pick 'My uploaded font' above to use it.",
    )

    copyright_holder = models.CharField(
        max_length=120, blank=True, help_text="Shown in the footer. Leave empty to use the brand name."
    )
    footer_text = models.CharField(max_length=200, blank=True, help_text="Optional extra line in the footer.")
    support_email = models.EmailField(blank=True, help_text="Shown in the footer as a contact link.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "branding"
        verbose_name_plural = "branding"

    def __str__(self):
        return self.brand_name

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def holder(self):
        return self.copyright_holder or self.brand_name
