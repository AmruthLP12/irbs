from django.core.management.base import BaseCommand

from apps.notifications.services import reminders_due


class Command(BaseCommand):
    help = "Remind owners of confirmed bookings that start soon. Safe to run repeatedly (e.g. from cron)."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)

    def handle(self, *args, hours, **options):
        self.stdout.write(f"{reminders_due(hours)} reminder(s) created.")
