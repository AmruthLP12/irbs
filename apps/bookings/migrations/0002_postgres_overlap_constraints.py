"""PostgreSQL-only overlap protection (essential-architecture §13).

On other engines this migration does nothing; services serialise writers by locking the
resource row instead (and SQLite uses IMMEDIATE transactions). Tests of the constraint run
on PostgreSQL only.
"""

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import migrations
from django.db.models import Func, Q


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


def booking_constraint():
    return ExclusionConstraint(
        name="no_overlapping_confirmed_bookings",
        expressions=[
            ("resource", RangeOperators.EQUAL),
            (
                TsTzRange("reserved_start_at", "reserved_end_at", RangeBoundary()),
                RangeOperators.OVERLAPS,
            ),
        ],
        condition=Q(status="CONFIRMED"),
    )


def block_constraint():
    return ExclusionConstraint(
        name="no_overlapping_active_blocks",
        expressions=[
            ("resource", RangeOperators.EQUAL),
            (TsTzRange("start_at", "end_at", RangeBoundary()), RangeOperators.OVERLAPS),
        ],
        condition=Q(is_active=True),
    )


def add(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    schema_editor.add_constraint(apps.get_model("bookings", "Booking"), booking_constraint())
    schema_editor.add_constraint(apps.get_model("bookings", "ResourceBlock"), block_constraint())


def remove(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.remove_constraint(apps.get_model("bookings", "ResourceBlock"), block_constraint())
    schema_editor.remove_constraint(apps.get_model("bookings", "Booking"), booking_constraint())


class Migration(migrations.Migration):
    dependencies = [("bookings", "0001_initial")]
    operations = [migrations.RunPython(add, remove)]
