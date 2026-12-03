from datetime import date, timedelta

from django import forms

from apps.organization.models import Department
from apps.resources.models import ResourceCategory

from .services import MAX_DAYS


class ReportFilterForm(forms.Form):
    start = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date", "class": "input"}, format="%Y-%m-%d"), label="From"
    )
    end = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date", "class": "input"}, format="%Y-%m-%d"), label="To"
    )
    category = forms.ModelChoiceField(
        ResourceCategory.objects.all(), required=False, widget=forms.Select(attrs={"class": "select"})
    )
    resource = forms.IntegerField(required=False)
    department = forms.ModelChoiceField(
        Department.objects.all(), required=False, widget=forms.Select(attrs={"class": "select"})
    )

    def clean(self):
        c = super().clean()
        if c.get("start") and c.get("end"):
            if c["end"] < c["start"]:
                self.add_error("end", "The end date cannot be before the start date.")
            elif (c["end"] - c["start"]).days >= MAX_DAYS:
                self.add_error("end", f"Choose a period of at most {MAX_DAYS} days.")
        return c


def default_period():
    today = date.today()
    first = today.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return {"start": first, "end": nxt - timedelta(days=1)}
