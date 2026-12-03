from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.organization.models import Department
from apps.resources.models import Resource
from apps.resources.selectors import visible_resources

DT = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
DT_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"]


class BookingForm(forms.Form):
    resource = forms.ModelChoiceField(queryset=Resource.objects.none())
    start = forms.DateTimeField(widget=DT, input_formats=DT_FORMATS, label="Starts")
    end = forms.DateTimeField(widget=DT, input_formats=DT_FORMATS, label="Ends", required=False)
    whole_day = forms.BooleanField(
        required=False,
        label="Whole opening hours",
        help_text="Use each day's full opening hours; the end time is ignored.",
    )
    repeat_until = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label="Book every open day until",
        help_text="Multi-day event: same times each open day from the start date (closed days skipped).",
    )
    title = forms.CharField(max_length=200)
    purpose = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)
    participant_count = forms.IntegerField(min_value=1, required=False, label="Expected participants")
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)
    contact_name = forms.CharField(max_length=150, required=False, label="Event contact")
    contact_email = forms.EmailField(required=False, label="Contact email")
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    beneficiary = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(), required=False, label="Book for"
    )
    on_behalf_reason = forms.CharField(required=False, label="Reason for booking on their behalf")

    def __init__(self, *args, actor, lock_resource=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.fields["resource"].queryset = visible_resources(actor).filter(
            is_active=True, booking_mode="TIME"
        )
        self.fields["department"].queryset = Department.objects.filter(is_active=True)
        if actor.has_perm("bookings.book_on_behalf"):
            self.fields["beneficiary"].queryset = get_user_model().objects.filter(is_active=True)
        else:  # never offered, never accepted
            del self.fields["beneficiary"], self.fields["on_behalf_reason"]
        if lock_resource:  # editing: one booking, resource fixed
            self.fields["resource"].disabled = True
            del self.fields["whole_day"], self.fields["repeat_until"]
            self.fields["end"].required = True

    def clean(self):
        c = super().clean()
        start, end, last = c.get("start"), c.get("end"), c.get("repeat_until")
        if start and not c.get("whole_day") and not self.errors.get("end"):
            if not end and "end" in self.fields and self.fields["end"].required is False:
                self.add_error("end", "Choose an end time, or tick whole opening hours.")
            elif end and last and timezone.localtime(end).date() != timezone.localtime(start).date():
                self.add_error("end", "For several days, the end time must be on the first day.")
        if start and last and last < timezone.localtime(start).date():
            self.add_error("repeat_until", "This cannot be before the start date.")
        return c

    def clean_participant_count(self):
        n = self.cleaned_data.get("participant_count")
        res = self.cleaned_data.get("resource")
        if n and res and res.capacity and n > res.capacity:
            raise forms.ValidationError(f"{res.name} holds at most {res.capacity} people.")
        return n

    @property
    def booking_data(self):
        c = self.cleaned_data
        return {
            "title": c["title"], "purpose": c["purpose"], "participant_count": c["participant_count"],
            "department": c["department"], "contact_name": c["contact_name"],
            "contact_email": c["contact_email"], "notes": c["notes"],
        }  # fmt: skip


class CancelForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)


class BlockForm(forms.Form):
    block_type = forms.ChoiceField(choices=[])
    start = forms.DateTimeField(widget=DT, input_formats=DT_FORMATS, label="From")
    end = forms.DateTimeField(widget=DT, input_formats=DT_FORMATS, label="Until")
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))
    cancel_conflicting = forms.BooleanField(
        required=False,
        label="Cancel the confirmed bookings listed above (their owners will see the reason)",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import ResourceBlock

        self.fields["block_type"].choices = ResourceBlock.BlockType.choices
