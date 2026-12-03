from django.urls import path

from . import views

urlpatterns = [
    path("", views.inbox, name="approval_inbox"),
    path("history/", views.history, name="approval_history"),
    path("<uuid:reference>/approve/", views.approve, name="approval_approve"),
    path("<uuid:reference>/reject/", views.reject, name="approval_reject"),
]
