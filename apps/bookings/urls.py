from django.urls import path

from . import views

urlpatterns = [
    path("calendar/", views.calendar_page, name="calendar"),
    path("api/calendar/resources/", views.resources_json, name="calendar_resources"),
    path("api/calendar/events/", views.events_json, name="calendar_events"),
    path("api/calendar/check/", views.check_json, name="calendar_check"),
]
