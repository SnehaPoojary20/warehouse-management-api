from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q


class UserProfile(models.Model):
    """Extra info for Django's built-in User: which role they have."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        AUDITOR = "auditor", "Auditor"
        TECHNICIAN = "technician", "Technician"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=Role.choices)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class Location(models.Model):
    """One square on the 5x5 grid. 25 rows total; A1 is the transfer point."""

    label = models.CharField(max_length=2, unique=True)  # "B2"
    column = models.CharField(max_length=1)  # "A".."E"
    row = models.PositiveSmallIntegerField()  # 1..5
    is_transfer_point = models.BooleanField(default=False)  # True only for A1

    class Meta:
        ordering = ["row", "column"]

    def __str__(self):
        return self.label


class Pallet(models.Model):
    pallet_number = models.CharField(max_length=50)
    barcode = models.CharField(max_length=100)
    item_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()

    # OneToOne = a location can hold at most one pallet.
    # location is empty (None) once the pallet is unloaded.
    location = models.OneToOneField(
        Location,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pallet",
    )

    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="loaded_pallets",
    )
    loaded_at = models.DateTimeField(auto_now_add=True)
    unloaded_at = models.DateTimeField(null=True, blank=True)  # set on unload

    class Meta:
        constraints = [
            # Pallet number / barcode must be unique only among pallets
            # currently in the warehouse, so old unloaded ones can be reused.
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(unloaded_at__isnull=True),
                name="unique_active_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"],
                condition=Q(unloaded_at__isnull=True),
                name="unique_active_barcode",
            ),
        ]

    def __str__(self):
        return f"{self.pallet_number} - {self.item_name}"


class Shuttle(models.Model):
    """Only one row is needed. Values are just stored, not simulated."""

    identifier = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=30, default="idle")
    battery_percent = models.PositiveSmallIntegerField(
        validators=[MaxValueValidator(100)]
    )

    def __str__(self):
        return self.identifier


class DailyOccupancy(models.Model):
    """One row per day; feeds the 7-day dashboard chart."""

    date = models.DateField(unique=True)
    occupied = models.PositiveSmallIntegerField()
    free = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date}: {self.occupied} occupied / {self.free} free"
