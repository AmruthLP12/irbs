from django.urls import path

from . import views

urlpatterns = [
    path("", views.directory, name="resource_directory"),
    path("new/", views.resource_create, name="resource_create"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/new/", views.category_edit, name="category_create"),
    path("categories/<int:pk>/", views.category_edit, name="category_edit"),
    path("features/", views.feature_list, name="feature_list"),
    path("features/new/", views.feature_edit, name="feature_create"),
    path("features/<int:pk>/", views.feature_edit, name="feature_edit"),
    path("<int:pk>/", views.detail, name="resource_detail"),
    path("<int:pk>/edit/", views.resource_edit, name="resource_edit"),
    path("<int:pk>/schedule/", views.schedule_edit, name="resource_schedule"),
    path("<int:pk>/rules/", views.rules_edit, name="resource_rules"),
]
