from datetime import date, datetime, time

from .models import AuditLog

SECRET_MARKERS = ("password", "token", "secret", "session", "csrf", "api_key")


def _clean(value):
    """JSON-safe copy with anything secret-looking dropped. Audit data must never hold secrets."""
    if isinstance(value, dict):
        return {
            str(k): _clean(v)
            for k, v in value.items()
            if not any(m in str(k).lower() for m in SECRET_MARKERS)
        }
    if isinstance(value, list | tuple | set):
        return [_clean(v) for v in value]
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)


def snapshot(obj, fields):
    return {f: getattr(obj, f if not hasattr(obj, f + "_id") else f + "_id") for f in fields}


def record(*, actor, action, obj=None, object_type="", object_id="", summary, before=None, after=None,
           reason="", is_override=False,
           ip=None):  # fmt: skip
    """Append an audit entry. Call inside the service's transaction."""
    if obj is not None:
        object_type, object_id = obj._meta.model_name, obj.pk
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None, action=action, object_type=object_type,
        object_id=str(object_id), summary=summary[:300], reason=reason, is_override=is_override,
        ip_address=ip,
        before_data=_clean(before) if before is not None else None,
        after_data=_clean(after) if after is not None else None,
    )  # fmt: skip
