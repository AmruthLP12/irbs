from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user. Auth stays Django-native; a future LDAP backend can be
    added through AUTHENTICATION_BACKENDS without touching booking ownership."""

    department = models.ForeignKey(
        "organization.Department",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="users",
    )
    employee_identifier = models.CharField(max_length=50, unique=True, null=True, blank=True)
    phone_number = models.CharField(max_length=30, blank=True)
    display_name = models.CharField(max_length=150, blank=True)

    class Meta:
        permissions = [("manage_users", "Can manage users and role assignments")]

    @property
    def name(self):
        return self.display_name or self.get_full_name() or self.username
