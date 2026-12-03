from django.http import HttpResponse
from django.views.decorators.http import require_GET

from .colors import readable_on
from .models import FONT_STACKS, BrandSettings

# model field -> daisyUI token. Colours that sit behind text also get a computed "-content" colour.
SURFACES = (("base_100", "base-100"), ("base_200", "base-200"), ("base_300", "base-300"))
FILLS = (
    ("neutral_color", "neutral"), ("primary_color", "primary"), ("secondary_color", "secondary"),
    ("accent_color", "accent"), ("info_color", "info"), ("success_color", "success"),
    ("warning_color", "warning"), ("error_color", "error"),
)  # fmt: skip


def render_css(brand):
    """Every theme colour and font as CSS custom properties, overriding the compiled fallback theme."""
    rules = [f"color-scheme:{'dark' if brand.theme_mode == 'DARK' else 'light'};"]
    rules += [f"--color-{token}:{getattr(brand, f)};" for f, token in SURFACES]
    rules.append(f"--color-base-content:{brand.text_color};")
    for field, token in FILLS:
        value = getattr(brand, field)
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
