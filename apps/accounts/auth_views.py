from django.contrib.auth import views as auth
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import render

from apps.audit import services as audit

from . import throttle


def _refused(form, message):
    """Show a refusal on an unbound form (no credentials are checked or echoed back)."""
    form.full_clean()
    form.cleaned_data = {}
    form.add_error(None, message)
    return form


LOCKED = "Too many failed sign-in attempts. Please wait a few minutes and try again."


class ThrottledLoginView(auth.LoginView):
    """Counts failures per username and per address; a locked-out attempt is refused before the
    password is even checked, and the message never reveals whether the account exists."""

    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")[:150]
        ip = throttle.client_ip(request)
        if throttle.login_blocked(username, ip):
            audit.record(
                actor=None, action="auth.locked_out", object_type="user", object_id=username[:64],
                summary=f"Sign-in refused (too many failures) for '{username[:60]}'", ip=ip or None,
            )  # fmt: skip
            form = _refused(AuthenticationForm(request), LOCKED)
            return render(request, self.template_name, {"form": form}, status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        username = self.request.POST.get("username", "")[:150]
        ip = throttle.client_ip(self.request)
        throttle.hit("login:user", username.lower())
        throttle.hit("login:ip", ip)
        audit.record(actor=None, action="auth.login_failed", object_type="user", object_id=username[:64],
                     summary=f"Failed sign-in for '{username[:60]}'", ip=ip or None)  # fmt: skip
        return super().form_invalid(form)

    def form_valid(self, form):
        throttle.clear("login:user", form.get_user().get_username().lower())
        audit.record(actor=form.get_user(), action="auth.login", obj=form.get_user(),
                     summary="Signed in", ip=throttle.client_ip(self.request) or None)  # fmt: skip
        return super().form_valid(form)


class ThrottledPasswordResetView(auth.PasswordResetView):
    """Limits reset e-mails per address so the form cannot be used to spam inboxes."""

    def post(self, request, *args, **kwargs):
        from datetime import timedelta

        from django.conf import settings

        from apps.branding.models import BrandSettings

        self.extra_email_context = {"brand": BrandSettings.load()}  # e-mails render without a request
        ip = throttle.client_ip(request)
        if throttle.count("reset:ip", ip, timedelta(hours=1)) >= settings.RESET_MAX_REQUESTS_PER_IP:
            form = _refused(self.form_class(), "Too many reset requests. Please try again later.")
            return render(request, self.template_name, {"form": form}, status=429)
        throttle.hit("reset:ip", ip)
        return super().post(request, *args, **kwargs)


class AuditedPasswordChangeView(auth.PasswordChangeView):
    def form_valid(self, form):
        audit.record(actor=self.request.user, action="auth.password_changed", obj=self.request.user,
                     summary="Changed own password", ip=throttle.client_ip(self.request) or None)  # fmt: skip
        return super().form_valid(form)
