from django.http import HttpResponse
from django.views.decorators.http import require_GET

from .colors import readable_on
from .models import DEFAULTS, FONT_STACKS, BrandSettings


def render_css(brand):
    """CSS custom properties that override the compiled theme. Only values that differ from the
    built-in defaults are written, so an untouched brand keeps the theme's own light/dark palette."""
    rules = []
    for field, token in (
        ("primary_color", "primary"),
        ("secondary_color", "secondary"),
        ("accent_color", "accent"),
    ):
        value = getattr(brand, field).lower()
        if value != DEFAULTS[field]:
            rules.append(f"--color-{token}:{value};--color-{token}-content:{readable_on(value)};")
    rules.append(
        f"--font-sans:{FONT_STACKS[brand.body_font]};--font-display:{FONT_STACKS[brand.heading_font]};"
    )
    css = f":root,html[data-theme]{{{''.join(rules)}}}\n"
    if brand.custom_font and "CUSTOM" in (brand.body_font, brand.heading_font):
        css = (f'@font-face{{font-family:"BrandCustom";src:url("{brand.custom_font.url}") format("woff2");'
               f"font-display:swap}}\n") + css  # fmt: skip
    return css


@require_GET
def brand_css(request):
    response = HttpResponse(render_css(BrandSettings.load()), content_type="text/css; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"  # the page links it with ?v=<updated_at>
    return response
