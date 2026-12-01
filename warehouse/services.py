"""Business rules for load / unload and the occupancy history."""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import DailyOccupancy, Location, Pallet

STORAGE_TOTAL = 24  # 5x5 grid minus the A1 transfer point


class StockError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def occupied_count():
    return Pallet.objects.filter(location__isnull=False).count()


def sync_today_snapshot():
    """Keep today's DailyOccupancy row equal to the live count (end-of-day-so-far)."""
    occupied = occupied_count()
    DailyOccupancy.objects.update_or_create(
        date=timezone.localdate(),
        defaults={"occupied": occupied, "free": STORAGE_TOTAL - occupied},
    )


def occupancy_history(days=7):
    """
    One entry per day for the last `days` days (UTC), oldest first.

    A day's value = occupied count at the END of that day. Today is the live count.
    A past day with no stored row had no load/unload, so it carries forward the
    previous day's value.
    """
    today = timezone.localdate()
    window = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    stored = {r.date: r.occupied for r in DailyOccupancy.objects.filter(date__gte=window[0])}
    prior = DailyOccupancy.objects.filter(date__lt=window[0]).order_by("-date").first()
    last = prior.occupied if prior else None
    live = occupied_count()

    history = []
    for day in window:
        if day == today:
            occupied = live
        else:
            occupied = stored.get(day, last)
        if occupied is None:  # before any data exists
            continue
        last = occupied
        history.append({
            "date": day.isoformat(),
            "occupied_count": occupied,
            "free_count": STORAGE_TOTAL - occupied,
            "total_capacity": STORAGE_TOTAL,
        })
    return history


def load_pallet(user, data):
    """Put a new pallet on a free storage location. All-or-nothing."""
    try:
        with transaction.atomic():
            try:
                loc = Location.objects.select_for_update().get(label=data["location"])
            except Location.DoesNotExist:
                raise StockError(f"Location {data['location']} does not exist.", 400)
            if loc.is_transfer_point:
                raise StockError("A1 is the transfer point and cannot store pallets.", 400)
            if Pallet.objects.filter(location=loc).exists():
                raise StockError(f"Location {loc.label} is already occupied.", 409)
            pallet = Pallet.objects.create(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                item_name=data["item_name"],
                quantity=data["quantity"],
                location=loc,
                loaded_by=user,
            )
            sync_today_snapshot()
            return pallet
    except IntegrityError:
        # Two people raced for the same slot / pallet number / barcode.
        raise StockError(
            "That location, pallet number or barcode was just taken. Refresh and retry.", 409
        )


def unload_pallet(label):
    """Return the pallet on `label` to A1; it leaves warehouse stock."""
    with transaction.atomic():
        try:
            loc = Location.objects.select_for_update().get(label=label)
        except Location.DoesNotExist:
            raise StockError(f"Location {label} does not exist.", 404)
        if loc.is_transfer_point:
            raise StockError("A1 is the transfer point; there is nothing to unload.", 400)
        pallet = Pallet.objects.select_for_update().filter(location=loc).first()
        if pallet is None:
            raise StockError(f"Location {label} is already empty.", 409)
        pallet.location = None
        pallet.unloaded_at = timezone.now()
        pallet.save(update_fields=["location", "unloaded_at"])
        sync_today_snapshot()
        return pallet