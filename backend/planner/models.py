import uuid

from django.db import models


class TripPlan(models.Model):
    """A computed trip, kept so the heatmap can be built for it afterwards."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created = models.DateTimeField(auto_now_add=True)
    departure = models.BigIntegerField(help_text="Unix time")
    load_lb = models.PositiveIntegerField()
    horizon_days = models.PositiveSmallIntegerField()
    geometries = models.JSONField(help_text="One [[lat, lon], ...] list per route")
