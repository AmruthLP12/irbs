from django.core.management.base import BaseCommand

from apps.bookings.services import complete_past_bookings


class Command(BaseCommand):
    help = "Mark confirmed bookings that have ended as completed (run from cron/systemd timer)."

    def handle(self, *args, **options):
        self.stdout.write(f"Completed {complete_past_bookings()} booking(s).")
