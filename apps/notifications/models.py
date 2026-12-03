from django.conf import settings
from django.db import models
from django.urls import reverse


class Notification(models.Model):
    """In-app message for one user. The target link is only a pointer: opening it still goes
    through the target view's own permission check, so a notification never grants access."""

    class Kind(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Booking request submitted"
        APPROVED = "APPROVED", "Booking approved"
        REJECTED = "REJECTED", "Booking rejected"
        CANCELLED = "CANCELLED", "Booking cancelled"
        CHANGED = "CHANGED", "Booking changed"
        BLOCKED = "BLOCKED", "Resource unavailable"
        REMINDER = "REMINDER", "Booking reminder"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    notification_type = models.CharField(max_length=12, choices=Kind)
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=500, blank=True)
    target_type = models.CharField(max_length=30, blank=True)  # "booking"
    target_id = models.CharField(max_length=64, blank=True)  # booking reference
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["recipient", "is_read", "created_at"])]

    def __str__(self):
        return f"{self.recipient_id}: {self.title}"

    @property
    def url(self):
        if self.target_type == "booking" and self.target_id:
            return reverse("booking_detail", args=[self.target_id])
        return ""


class NotificationPreference(models.Model):
    """Per-user choice. Email additionally needs NOTIFICATION_EMAIL on and an address on file."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preference"
    )
    email_enabled = models.BooleanField(default=True, verbose_name="Also email me")

    def __str__(self):
        return f"{self.user_id}: email {'on' if self.email_enabled else 'off'}"
