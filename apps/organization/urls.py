from django.urls import path

from . import views

urlpatterns = [
    path("", views.department_list, name="department_list"),
    path("new/", views.department_create, name="department_create"),
    path("<int:pk>/", views.department_edit, name="department_edit"),
]
