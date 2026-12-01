from django.contrib import admin

from .models import DailyOccupancy, Location, Pallet, Shuttle, UserProfile

for model in (UserProfile, Location, Pallet, Shuttle, DailyOccupancy):
    admin.site.register(model)