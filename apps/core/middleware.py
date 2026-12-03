"""Extra response headers. Django's SecurityMiddleware already sets nosniff, referrer policy and
HSTS; this adds a Content-Security-Policy and a Permissions-Policy.

The policy forbids inline scripts and handlers (the templates contain none). Inline styles stay
allowed because the calendar library sets element styles."""

from django.conf import settings

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        name = (
            "Content-Security-Policy-Report-Only" if settings.CSP_REPORT_ONLY else "Content-Security-Policy"
        )
        response.headers.setdefault(name, CSP)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS)
        return response
