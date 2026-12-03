import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Booking(models.Model):
    """A request/reservation of one resource for a time interval [start_at, end_at).
    Date-based bookings are not implemented yet (booking_mode is snapshotted for them)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"

    # Only CONFIRMED blocks a slot (pending requests never hold one in this release).
    BLOCKING_STATUSES = (Status.CONFIRMED,)

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # Shared by the one-per-day bookings created together by a multi-day request.
    series = models.UUIDField(null=True, blank=True, editable=False, db_index=True)
    resource = models.ForeignKey("resources.Resource", on_delete=models.PROTECT, related_name="bookings")
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_bookings"
    )
    beneficiary = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="beneficiary_bookings",
    )  # fmt: skip
    on_behalf_reason = models.TextField(blank=True)
    department = models.ForeignKey(
        "organization.Department",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    title = models.CharField(max_length=200)
    purpose = models.TextField(blank=True)
    booking_mode = models.CharField(max_length=4, default="TIME")
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    # Conflict interval = [start - buffer_before, end + buffer_after), snapshotted at write time.
    # Never user-editable; recomputed by services on every authorised time change.
    reserved_start_at = models.DateTimeField(editable=False)
    reserved_end_at = models.DateTimeField(editable=False)
    participant_count = models.PositiveIntegerField(null=True, blank=True)
    contact_name = models.CharField(max_length=150, blank=True)
    contact_email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    cancellation_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_at"]
        permissions = [
            ("manage_any_booking", "Can view, edit and cancel any booking"),
            ("book_on_behalf", "Can create bookings on behalf of other users"),
            ("view_reports", "Can view reports and export CSV"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(start_at__lt=F("end_at")), name="booking_start_before_end"),
            models.CheckConstraint(
                condition=Q(reserved_start_at__lt=F("reserved_end_at"))
                & Q(reserved_start_at__lte=F("start_at"))
                & Q(reserved_end_at__gte=F("end_at")),
                name="booking_reserved_covers_interval",
            ),
        ]
        indexes = [
            models.Index(fields=["resource", "status"]),
            models.Index(fields=["requester", "status"]),
            models.Index(fields=["start_at", "end_at"]),
        ]

    def __str__(self):
        return f"{self.title} · {self.resource.code} · {self.start_at:%Y-%m-%d %H:%M}"

    @property
    def is_blocking(self):
        return self.status in self.BLOCKING_STATUSES

    @property
    def owner(self):
        return self.beneficiary or self.requester


class BookingStatusHistory(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=10, blank=True)
    to_status = models.CharField(max_length=10)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.booking_id}: {self.from_status or '-'} → {self.to_status}"


class ResourceBlock(models.Model):
    """Maintenance, cleaning, events… Active blocks prevent bookings in [start_at, end_at)."""

    class BlockType(models.TextChoices):
        MAINTENANCE = "MAINTENANCE", "Maintenance"
        CLEANING = "CLEANING", "Cleaning"
        SETUP = "SETUP", "Setup"
        EVENT = "EVENT", "Institutional event"
        SAFETY = "SAFETY", "Safety restriction"
        OTHER = "OTHER", "Other"

    resource = models.ForeignKey("resources.Resource", on_delete=models.PROTECT, related_name="blocks")
    block_type = models.CharField(max_length=12, choices=BlockType, default=BlockType.MAINTENANCE)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    reason = models.TextField()
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_at"]
        permissions = [("manage_resource_blocks", "Can manage blocks on assigned resources")]
        constraints = [
            models.CheckConstraint(condition=Q(start_at__lt=F("end_at")), name="block_start_before_end")
        ]
        indexes = [models.Index(fields=["resource", "is_active", "start_at", "end_at"])]

    def __str__(self):
        return f"{self.get_block_type_display()} · {self.resource.code} · {self.start_at:%Y-%m-%d %H:%M}"
