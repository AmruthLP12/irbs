from django.conf import settings
from django.db import models


class BookingApproval(models.Model):
    """One recorded decision on a booking. A booking that is rescheduled back to pending and
    decided again simply gets another row. Single-stage for now (`stage` keeps room for more)."""

    class Decision(models.TextChoices):
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    booking = models.ForeignKey("bookings.Booking", on_delete=models.CASCADE, related_name="approvals")
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    stage = models.PositiveSmallIntegerField(default=1)
    decision = models.CharField(max_length=10, choices=Decision)
    comment = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-decided_at", "-pk"]
        permissions = [("approve_booking", "Can approve or reject booking requests on assigned resources")]
        indexes = [models.Index(fields=["approver", "decision"])]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(decision="REJECTED") | ~models.Q(comment=""),
                name="rejection_requires_reason",
            )
        ]

    def __str__(self):
        return f"{self.get_decision_display()} by {self.approver}"
