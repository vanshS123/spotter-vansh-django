import logging

from django.shortcuts import render
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RouteRequestSerializer
from .services import optimize_route

logger = logging.getLogger(__name__)


class MapView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request: Request):
        return render(request, "route_map.html")


class RouteOptimizeView(APIView):
    """POST /api/route/optimize/"""

    throttle_scope = "anon"

    def post(self, request: Request) -> Response:
        serializer = RouteRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"success": False, "error": {"code": status.HTTP_400_BAD_REQUEST, "message": serializer.errors}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        start = serializer.validated_data["start"]
        end   = serializer.validated_data["end"]
        logger.info("Route request: '%s' → '%s'", start, end)

        try:
            result = optimize_route(start, end)
        except ValueError as exc:
            logger.warning("Route error: %s", exc)
            return Response(
                {"success": False, "error": {"code": status.HTTP_422_UNPROCESSABLE_ENTITY, "message": str(exc)}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except Exception as exc:
            logger.exception("Unexpected error: %s", exc)
            return Response(
                {"success": False, "error": {"code": status.HTTP_500_INTERNAL_SERVER_ERROR, "message": "An unexpected error occurred."}},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({"success": True, **result}, status=status.HTTP_200_OK)


class HealthCheckView(APIView):
    """GET /api/health/"""

    def get(self, request: Request) -> Response:
        from .fuel_data import load_fuel_data
        try:
            df = load_fuel_data()
            return Response({"status": "ok", "service": "Fuel Route Optimizer", "fuel_stops_loaded": len(df), "data_status": "ok"})
        except Exception as exc:
            return Response({"status": "ok", "service": "Fuel Route Optimizer", "fuel_stops_loaded": 0, "data_status": f"error: {exc}"})
