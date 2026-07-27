"""Decodes a canary marker from possibly-leaked text and reports which
reveal produced it. Usage:

    python manage.py decode_canary "<pasted suspect text>"
"""

from django.core.management.base import BaseCommand

from gate import canary, dynamo


class Command(BaseCommand):
    help = "Decode a canary marker from possibly-leaked text and look up which reveal produced it"

    def add_arguments(self, parser):
        parser.add_argument("text", help="The (possibly leaked) text to scan for a canary marker")

    def handle(self, *args, **options):
        marker_id = canary.extract_marker(options["text"])
        if not marker_id:
            self.stdout.write(self.style.WARNING("No canary marker found in the given text."))
            return

        self.stdout.write(f"Marker found: {marker_id}")
        record = dynamo.lookup_canary(marker_id)
        if not record:
            self.stdout.write(
                self.style.WARNING("Marker decoded, but no matching log entry (wrong environment, or table cleared).")
            )
            return

        self.stdout.write(
            self.style.SUCCESS(f"Revealed to IP {record.get('ip')} at unix time {record.get('revealed_at')}")
        )
