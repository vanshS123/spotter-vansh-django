from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    """Validates incoming route optimization requests."""

    start = serializers.CharField(
        max_length=200,
        help_text="Start location within the USA (e.g. 'New York, NY' or '350 5th Ave, New York, NY')",
    )
    end = serializers.CharField(
        max_length=200,
        help_text="End location within the USA (e.g. 'Los Angeles, CA' or '1 Infinite Loop, Cupertino, CA')",
    )

    def validate_start(self, value: str) -> str:
        return value.strip()

    def validate_end(self, value: str) -> str:
        return value.strip()

    def validate(self, data: dict) -> dict:
        if data.get("start", "").lower() == data.get("end", "").lower():
            raise serializers.ValidationError("Start and end locations must be different.")
        return data


class FuelStopSerializer(serializers.Serializer):
    """Represents a single point on the trip (origin, fuel stop, or destination)."""

    stop_number = serializers.IntegerField()
    type = serializers.ChoiceField(choices=["origin", "fuel_stop", "destination"])
    name = serializers.CharField()
    address = serializers.CharField(required=False, allow_null=True)
    city = serializers.CharField(required=False, allow_null=True)
    state = serializers.CharField(required=False, allow_null=True)
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    retail_price_per_gallon = serializers.FloatField(required=False, allow_null=True)
    gallons_purchased = serializers.FloatField(required=False, allow_null=True)
    cost_at_stop = serializers.FloatField(required=False, allow_null=True)
    cumulative_distance_miles = serializers.FloatField()


class RouteSummarySerializer(serializers.Serializer):
    """High-level route statistics."""

    start = serializers.CharField()
    end = serializers.CharField()
    total_distance_miles = serializers.FloatField()
    estimated_duration_hours = serializers.FloatField()
    total_fuel_stops = serializers.IntegerField()
    total_gallons_used = serializers.FloatField()
    total_fuel_cost_usd = serializers.FloatField()
    vehicle_range_miles = serializers.FloatField()
    vehicle_mpg = serializers.FloatField()


class RouteResponseSerializer(serializers.Serializer):
    """Full response envelope for the route optimization endpoint."""

    success = serializers.BooleanField()
    route_summary = RouteSummarySerializer()
    map_url = serializers.CharField(
        help_text="Open in a browser to see the interactive Leaflet map with all stops"
    )
    fuel_stops = FuelStopSerializer(many=True)
    route_geometry = serializers.DictField(
        help_text="GeoJSON LineString — render directly in Leaflet, Mapbox, etc."
    )
