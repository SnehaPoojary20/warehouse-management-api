"""Idempotent demo data: python manage.py seed_demo

- 25 locations (A1 = transfer point), one shuttle
- 3 demo users, read from EVAL_* env vars (created or updated, never duplicated)
- sample pallets + 6 days of history, ONLY on a database with no pallets yet
"""
import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from warehouse import services
from warehouse.models import DailyOccupancy, Location, Pallet, Shuttle, UserProfile

User = get_user_model()

DEMO_USERS = [("ADMIN", "admin"), ("AUDITOR", "auditor"), ("TECHNICIAN", "technician")]

# (pallet_number, barcode, item, qty, location)
SAMPLE_PALLETS = [
    ("PAL-1001", "8901000000011", "Steel bolts M8", 500, "B1"),
    ("PAL-1002", "8901000000028", "Copper wire 2mm", 120, "C2"),
    ("PAL-1003", "8901000000035", "LED panels", 60, "E1"),
    ("PAL-1004", "8901000000042", "Packing tape", 300, "A3"),
    ("PAL-1005", "8901000000059", "Bearings 6204", 240, "D3"),
    ("PAL-1006", "8901000000066", "Safety gloves", 800, "B4"),
    ("PAL-1007", "8901000000073", "Hydraulic oil 5L", 40, "E5"),
    ("PAL-1008", "8901000000080", "Cable ties", 1500, "C5"),
]

# Occupied count at the end of each of the 6 days before today (oldest first).
HISTORY = [3, 5, 4, 6, 7, 6]


class Command(BaseCommand):
    help = "Create demo users, locations, shuttle, sample pallets and history (idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        self.seed_locations()
        self.seed_shuttle()
        self.seed_users()
        self.seed_pallets_and_history()
        self.stdout.write(self.style.SUCCESS("seed_demo finished."))

    def seed_locations(self):
        for row in range(1, 6):
            for col in "ABCDE":
                Location.objects.update_or_create(
                    label=f"{col}{row}",
                    defaults={"column": col, "row": row,
                              "is_transfer_point": (col, row) == ("A", 1)},
                )

    def seed_shuttle(self):
        Shuttle.objects.get_or_create(
            identifier="SHUTTLE-01", defaults={"status": "idle", "battery_percent": 87}
        )

    def seed_users(self):
        for prefix, role in DEMO_USERS:
            username = os.environ.get(f"EVAL_{prefix}_USERNAME")
            password = os.environ.get(f"EVAL_{prefix}_PASSWORD")
            if not username or not password:
                self.stderr.write(f"EVAL_{prefix}_USERNAME / _PASSWORD not set; skipping {role}.")
                continue
            user, _ = User.objects.get_or_create(username=username)
            user.set_password(password)  # also re-syncs the password on re-run
            user.is_active = True
            user.save()
            UserProfile.objects.update_or_create(user=user, defaults={"role": role})

    def seed_pallets_and_history(self):
        if Pallet.objects.exists():
            self.stdout.write("Pallets already exist; leaving stock and history untouched.")
            return
        loader = User.objects.filter(profile__role="technician").first()
        for number, barcode, item, qty, label in SAMPLE_PALLETS:
            Pallet.objects.create(
                pallet_number=number, barcode=barcode, item_name=item, quantity=qty,
                location=Location.objects.get(label=label), loaded_by=loader,
            )
        today = timezone.localdate()
        for i, occupied in enumerate(HISTORY):
            day = today - timedelta(days=len(HISTORY) - i)
            DailyOccupancy.objects.update_or_create(
                date=day,
                defaults={"occupied": occupied, "free": services.STORAGE_TOTAL - occupied},
            )
        services.sync_today_snapshot()