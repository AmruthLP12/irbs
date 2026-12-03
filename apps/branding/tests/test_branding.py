import io

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.audit.models import AuditLog
from apps.branding.colors import contrast, readable_on
from apps.branding.forms import BrandSettingsForm
from apps.branding.models import FONT_STACKS, BrandSettings
from apps.branding.presets import COLOR_FIELDS, PRESETS
from apps.branding.views import render_css


def png(name="logo.png", fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def data(**over):
    base = {"brand_name": "Raman Institute", "slogan": "Book it", "theme": "IRBS_LIGHT", "theme_mode": "LIGHT",
            **PRESETS["IRBS_LIGHT"]["colors"], "heading_font": "SERIF", "body_font": "SYSTEM"}  # fmt: skip
    return {**base, **over}


@pytest.fixture
def root(client, db):
    u = get_user_model().objects.create_superuser("root", "r@example.org", "x" * 14)
    client.force_login(u)
    return u


def test_defaults_and_singleton(db):
    b = BrandSettings.load()
    assert b.brand_name == "IRBS" and BrandSettings.load().pk == b.pk == 1
    assert BrandSettings.objects.count() == 1


def test_css_emits_every_colour_and_font(db):
    css = render_css(BrandSettings.load())
    for token in ("base-100", "base-200", "base-300", "base-content", "neutral", "primary", "secondary",
                  "accent", "info", "success", "warning", "error"):  # fmt: skip
        assert f"--color-{token}:" in css, token
    assert "--font-display:" in css and "color-scheme:light" in css
    b = BrandSettings.load()
    b.primary_color, b.theme_mode = "#112233", "DARK"
    css = render_css(b)
    assert (
        "--color-primary:#112233" in css
        and "--color-primary-content:#ffffff" in css
        and "color-scheme:dark" in css
    )


def test_button_text_colour_is_always_readable():
    for c in ("#ffff00", "#808080", "#000000", "#005455", "#ff0000", "#0000ff"):
        assert contrast(c, readable_on(c)) >= 4.5, c


def test_every_preset_is_complete_and_valid():
    for key, p in PRESETS.items():
        assert set(p["colors"]) == set(COLOR_FIELDS), key
        assert all(len(v) == 7 and v.startswith("#") for v in p["colors"].values()), key
        assert (
            p["mode"] in ("LIGHT", "DARK")
            and p["heading_font"] in FONT_STACKS
            and p["body_font"] in FONT_STACKS
        )
        assert BrandSettingsForm(data(theme=key, theme_mode=p["mode"], **p["colors"],
                                      heading_font=p["heading_font"], body_font=p["body_font"])).is_valid(), key  # fmt: skip
        assert contrast(p["colors"]["text_color"], p["colors"]["base_100"]) >= 7, key  # presets read well


def test_any_colour_combination_saves_and_only_bad_hex_is_refused(db):
    assert BrandSettingsForm(data(theme_mode="DARK", primary_color="#101010")).is_valid()  # no contrast gate
    assert BrandSettingsForm(data(primary_color="#ffff00")).is_valid()
    for field in COLOR_FIELDS:
        assert not BrandSettingsForm(data(**{field: "red"})).is_valid(), field


def test_theme_picker_ships_presets_to_the_admin_script(db):
    attr = BrandSettingsForm(instance=BrandSettings.load()).fields["theme"].widget.attrs["data-presets"]
    assert '"MIDNIGHT"' in attr and '"primary_color"' in attr and '"heading_font"' in attr


def test_saving_a_hard_to_read_pair_warns_but_succeeds(client, root, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    BrandSettings.load()
    r = client.post(reverse("admin:branding_brandsettings_change", args=[1]),
                    data(text_color="#f0f0f0", base_100="#ffffff"), follow=True)  # fmt: skip
    assert BrandSettings.load().text_color == "#f0f0f0"
    assert "hard to read" in r.content.decode()


def test_logo_validation(db):
    ok = BrandSettingsForm(data(), {"logo": png()}, instance=BrandSettings.load())
    assert ok.is_valid(), ok.errors
    svg = SimpleUploadedFile("x.png", b"<svg onload=alert(1)></svg>", content_type="image/png")
    assert not BrandSettingsForm(data(), {"logo": svg}, instance=BrandSettings.load()).is_valid()
    gif = png("a.gif", "GIF")
    assert not BrandSettingsForm(data(), {"logo": gif}, instance=BrandSettings.load()).is_valid()


def test_custom_font_rules(db):
    needs_file = BrandSettingsForm(data(body_font="CUSTOM"), instance=BrandSettings.load())
    assert "custom_font" in needs_file.errors
    bad = SimpleUploadedFile("f.woff2", b"not a font", content_type="font/woff2")
    assert not BrandSettingsForm(
        data(body_font="CUSTOM"), {"custom_font": bad}, instance=BrandSettings.load()
    ).is_valid()
    ttf = SimpleUploadedFile("f.ttf", b"wOF2....", content_type="font/ttf")
    assert not BrandSettingsForm(
        data(body_font="CUSTOM"), {"custom_font": ttf}, instance=BrandSettings.load()
    ).is_valid()
    good = SimpleUploadedFile("f.woff2", b"wOF2" + b"\0" * 50, content_type="font/woff2")
    f = BrandSettingsForm(data(body_font="CUSTOM"), {"custom_font": good}, instance=BrandSettings.load())
    assert f.is_valid(), f.errors


def test_admin_edit_applies_everywhere_and_is_audited(client, root, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    url = reverse("admin:branding_brandsettings_change", args=[1])
    BrandSettings.load()
    r = client.post(url, data(brand_name="Raman Research", slogan="Rooms and halls", primary_color="#123456", theme="CUSTOM",
                              copyright_holder="RRI", footer_text="Open 9-5", logo=png()))  # fmt: skip
    assert r.status_code == 302, getattr(r, "context", None) and r.context["adminform"].form.errors
    page = client.get(reverse("dashboard")).content.decode()
    assert "Raman Research" in page and "Rooms and halls" in page and "&copy;" in page
    assert "RRI" in page and "Open 9-5" in page and "<img" in page
    assert AuditLog.objects.filter(action="branding.updated").count() == 1
    assert "--color-primary:#123456" in client.get(reverse("brand_css")).content.decode()


def test_admin_has_no_add_delete_or_list(client, root):
    BrandSettings.load()
    assert client.get(reverse("admin:branding_brandsettings_add")).status_code == 403
    assert client.get(reverse("admin:branding_brandsettings_changelist")).status_code == 302
    assert (
        client.post(reverse("admin:branding_brandsettings_delete", args=[1]), {"post": "yes"}).status_code
        == 403
    )


def test_non_staff_cannot_edit_branding(client, db):
    BrandSettings.load()
    u = get_user_model().objects.create_user("plain", password="x" * 14)
    client.force_login(u)
    r = client.post(reverse("admin:branding_brandsettings_change", args=[1]), data(brand_name="Hacked"))
    assert r.status_code == 302 and BrandSettings.load().brand_name == "IRBS"


def test_login_page_has_navbar_footer_and_year(client, db):
    from django.utils import timezone

    b = BrandSettings.load()
    b.login_message = "Welcome to the booking portal"
    b.save()
    html = client.get(reverse("login")).content.decode()
    assert "<header" in html and "<footer" in html and "Welcome to the booking portal" in html
    assert f"&copy; {timezone.now().year} IRBS" in html


def test_footer_on_every_authenticated_page(client, root):
    for name in ("dashboard", "calendar", "my_bookings", "resource_directory", "profile"):
        assert "<footer" in client.get(reverse(name)).content.decode(), name


def test_dark_mode_sets_theme(client, root):
    b = BrandSettings.load()
    b.theme_mode = "DARK"
    b.save()
    assert 'data-theme="irbs-dark"' in client.get(reverse("dashboard")).content.decode()
