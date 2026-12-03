from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("departments/", include("apps.organization.urls")),
    path("resources/", include("apps.resources.urls")),
    path("approvals/", include("apps.approvals.urls")),
    path("audit/", include("apps.audit.urls")),
    path("", include("apps.bookings.urls")),
    path("", views.dashboard, name="dashboard"),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
