import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


def resource_image_path(instance, filename):
    """Never trust the uploaded filename."""
    return f"resources/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class ResourceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    icon = models.CharField(
        max_length=50,
        blank=True,
        help_text="Lucide icon name, e.g. 'building', 'car', 'projector'.",
    )
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "resource categories"

    def __str__(self):
        return self.name


class ResourceFeature(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True)
    icon = models.CharField(max_length=50, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Resource(models.Model):
    class BookingMode(models.TextChoices):
        TIME = "TIME", "Time-based"
        DATE = "DATE", "Date-based"

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30, unique=True)
    category = models.ForeignKey(
        ResourceCategory, on_delete=models.PROTECT, related_name="resources"
    )
    description = models.TextField(blank=True)
    location_name = models.CharField(max_length=150, blank=True)
    building = models.CharField(max_length=100, blank=True)
    floor = models.CharField(max_length=30, blank=True)
    room_number = models.CharField(max_length=30, blank=True)
    capacity = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Descriptive (e.g. seats). Not the number of simultaneous bookings.",
    )
    image = models.ImageField(upload_to=resource_image_path, blank=True)
    booking_mode = models.CharField(max_length=4, choices=BookingMode, default=BookingMode.TIME)
    features = models.ManyToManyField(ResourceFeature, blank=True, related_name="resources")
    # Descriptive, non-critical metadata only. Never scheduling or authorization rules.
    attributes = models.JSONField(default=dict, blank=True)
    coordinators = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="ResourceCoordinatorAssignment",
        related_name="coordinated_resources",
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(fields=["is_active", "category"]),
            models.Index(fields=["is_active", "display_order"]),
        ]
        permissions = [
            ("manage_resource", "Can manage resources, categories and features"),
            ("manage_resource_schedule", "Can manage schedules of assigned resources"),
            ("manage_resource_rules", "Can manage booking rules of assigned resources"),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    @property
    def location_display(self):
        parts = [self.location_name, self.building, f"Floor {self.floor}" if self.floor else "",
                 f"Room {self.room_number}" if self.room_number else ""]  # fmt: skip
        return ", ".join(p for p in parts if p)


class ResourceCoordinatorAssignment(models.Model):
    """Resource-specific authority. Holding the coordinator role alone grants nothing."""

    resource = models.ForeignKey(
        Resource, on_delete=models.CASCADE, related_name="coordinator_links"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coordinator_links"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["resource", "user"], name="unique_coordinator_per_resource"
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.resource.code}"


class ResourceSchedule(models.Model):
    """Weekly opening interval. weekday follows Python: Monday=0 … Sunday=6.
    A day with no rows is closed."""

    class Weekday(models.IntegerChoices):
        MON = 0, "Monday"
        TUE = 1, "Tuesday"
        WED = 2, "Wednesday"
        THU = 3, "Thursday"
        FRI = 4, "Friday"
        SAT = 5, "Saturday"
        SUN = 6, "Sunday"

    resource = models.ForeignKey(Resource, on_delete=models.CASCADE, related_name="schedules")
    weekday = models.PositiveSmallIntegerField(choices=Weekday)
    opens_at = models.TimeField()
    closes_at = models.TimeField()
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["weekday", "opens_at"]

    def __str__(self):
        return f"{self.resource.code} {self.get_weekday_display()} {self.opens_at}-{self.closes_at}"

    def clean(self):
        if self.opens_at and self.closes_at and self.opens_at >= self.closes_at:
            raise ValidationError(
                "Closing time must be after opening time (overnight hours are not supported)."
            )
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValidationError("'Valid from' must not be after 'valid until'.")

    def applies_on(self, day):
        return (
            self.weekday == day.weekday()
            and (self.valid_from is None or self.valid_from <= day)
            and (self.valid_until is None or day <= self.valid_until)
        )


class ResourceBookingRule(models.Model):
    class ApprovalMode(models.TextChoices):
        AUTO = "AUTO", "Automatic confirmation"
        REQUIRED = "REQUIRED", "Approval required"

    class Visibility(models.TextChoices):
        AVAILABILITY = "AVAILABILITY", "Availability only"
        BASIC = "BASIC", "Basic booking information"
        FULL = "FULL", "Full details for everyone"

    resource = models.OneToOneField(Resource, on_delete=models.CASCADE, related_name="rule")
    approval_mode = models.CharField(
        max_length=10, choices=ApprovalMode, default=ApprovalMode.REQUIRED
    )
    minimum_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    maximum_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    slot_interval_minutes = models.PositiveIntegerField(null=True, blank=True)
    minimum_notice_minutes = models.PositiveIntegerField(default=0)
    maximum_advance_days = models.PositiveIntegerField(null=True, blank=True)
    buffer_before_minutes = models.PositiveIntegerField(default=0)
    buffer_after_minutes = models.PositiveIntegerField(default=0)
    allow_recurring = models.BooleanField(default=False)
    allow_booking_on_behalf = models.BooleanField(default=False)
    cancellation_cutoff_minutes = models.PositiveIntegerField(null=True, blank=True)
    max_active_bookings_per_user = models.PositiveIntegerField(null=True, blank=True)
    pending_holds_slot = models.BooleanField(default=False)
    calendar_visibility = models.CharField(
        max_length=12, choices=Visibility, default=Visibility.BASIC
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Rules for {self.resource.code}"

    def clean(self):
        lo, hi = self.minimum_duration_minutes, self.maximum_duration_minutes
        if lo and hi and lo > hi:
            raise ValidationError("Minimum duration cannot exceed maximum duration.")
        if self.slot_interval_minutes == 0:
            raise ValidationError("Slot interval must be at least 1 minute (or left blank).")
