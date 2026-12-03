from django.urls import path

from . import views
from . import views_bookings as b

urlpatterns = [
    path("calendar/", views.calendar_page, name="calendar"),
    path("calendar/side/", views.calendar_side, name="calendar_side"),
    path("api/calendar/resources/", views.resources_json, name="calendar_resources"),
    path("api/calendar/events/", views.events_json, name="calendar_events"),
    path("api/calendar/check/", views.check_json, name="calendar_check"),
    path("bookings/", b.my_bookings, name="my_bookings"),
    path("bookings/new/", b.booking_create, name="booking_create"),
    path("bookings/<uuid:reference>/", b.booking_detail, name="booking_detail"),
    path("bookings/<uuid:reference>/edit/", b.booking_edit, name="booking_edit"),
    path("bookings/<uuid:reference>/cancel/", b.booking_cancel, name="booking_cancel"),
    path("resources/<int:pk>/blocks/", b.resource_blocks, name="resource_blocks"),
    path("blocks/<int:pk>/remove/", b.block_remove, name="block_remove"),
]
