from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        response.data = {
            "success": False,
            "error": {"code": response.status_code, "message": _flatten_errors(response.data)},
        }
    else:
        response = Response(
            {"success": False, "error": {"code": status.HTTP_500_INTERNAL_SERVER_ERROR, "message": "An unexpected server error occurred."}},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return response


def _flatten_errors(data):
    if isinstance(data, str):
        return data
    if isinstance(data, list):
        return " ".join(str(e) for e in data)
    if isinstance(data, dict):
        parts = []
        for key, value in data.items():
            if key == "non_field_errors":
                parts.append(_flatten_errors(value))
            else:
                parts.append(f"{key}: {_flatten_errors(value)}")
        return " | ".join(parts)
    return str(data)
