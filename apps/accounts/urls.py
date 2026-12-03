from django.contrib.auth import views as auth
from django.urls import path

from . import auth_views, views

urlpatterns = [
    path("login/", auth_views.ThrottledLoginView.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("password-change/", auth_views.AuditedPasswordChangeView.as_view(), name="password_change"),
    path("password-change/done/", auth.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("password-reset/", auth_views.ThrottledPasswordResetView.as_view(), name="password_reset"),
    path("password-reset/done/", auth.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "reset/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("reset/done/", auth.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("profile/", views.profile, name="profile"),
    path("users/", views.user_list, name="user_list"),
    path("users/new/", views.user_create, name="user_create"),
    path("users/<int:pk>/", views.user_edit, name="user_edit"),
]
