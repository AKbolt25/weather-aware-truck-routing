from datetime import datetime

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import providers, services
from .geo import miles
from .models import TripPlan


class PlaceField(serializers.Serializer):
    """Either a picked suggestion (label, lat, lon) or just typed text (label)."""

    label = serializers.CharField(max_length=200)
    lat = serializers.FloatField(min_value=-85, max_value=85, required=False)
    lon = serializers.FloatField(min_value=-180, max_value=180, required=False)


class TripRequest(serializers.Serializer):
    origin = PlaceField()
    destination = PlaceField()
    departure = serializers.RegexField(r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")
    load_lb = serializers.IntegerField(min_value=0, max_value=80_000)
    every = serializers.ChoiceField(choices=[10, 25, 50])

    def validate_departure(self, value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            raise serializers.ValidationError("Enter a real date and time.")


def _fail(message, code):
    return Response({"error": str(message)}, status=code)


def _first_error(errors):
    field, detail = next(iter(errors.items()))
    while isinstance(detail, dict):
        detail = next(iter(detail.values()))
    return f"{field.replace('_lb', '').replace('_', ' ').capitalize()}: {detail[0]}"


@api_view(["GET"])
def config(request):
    return Response({"demo": settings.DEMO_DATA})


@api_view(["GET"])
def places(request):
    query = request.query_params.get("q", "").strip()[:100]
    if len(query) < 2:
        return Response([])
    try:
        return Response(providers.suggest_places(query))
    except providers.ProviderError as e:
        return _fail(e, status.HTTP_502_BAD_GATEWAY)


@api_view(["POST"])
def plan(request):
    form = TripRequest(data=request.data)
    if not form.is_valid():
        return _fail(_first_error(form.errors), status.HTTP_400_BAD_REQUEST)
    data = form.validated_data
    try:
        origin, dest = (
            p if "lat" in p and "lon" in p else providers.find_place(p["label"])
            for p in (data["origin"], data["destination"])
        )
        if miles(
            (origin["lat"], origin["lon"]), (dest["lat"], dest["lon"])
        ) < 1:
            return _fail("Origin and destination are the same place.", 400)
        return Response(
            services.plan_trip(origin, dest, data["departure"], data["load_lb"], data["every"])
        )
    except (services.InvalidDeparture, providers.TripNotRoutable) as e:
        return _fail(e, status.HTTP_400_BAD_REQUEST)
    except providers.ProviderError as e:
        return _fail(e, status.HTTP_502_BAD_GATEWAY)


@api_view(["GET"])
def heatmap(request, plan_id):
    trip = get_object_or_404(TripPlan, id=plan_id)
    try:
        return Response(services.build_heatmap(trip))
    except providers.ProviderError as e:
        return _fail(e, status.HTTP_502_BAD_GATEWAY)
