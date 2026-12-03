from django.urls import reverse

from apps.accounts.models import User


def test_page_content_blocks_render_in_shell(client, db):
    """A {% block %} inside an {% include %} is silently dropped; make sure pages render."""
    client.force_login(User.objects.create_user("u", "u@example.org", "S3cure-pass-phrase!"))
    assert "Welcome back" in client.get(reverse("dashboard")).content.decode()
    assert "Account" in client.get(reverse("profile")).content.decode()
