from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


def _first_message(value):
    """Dig the first human-readable message out of nested DRF error data."""
    if isinstance(value, (list, tuple)):
        for item in value:
            message = _first_message(item)
            if message:
                return message
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            message = _first_message(item)
            if message:
                if key in ("non_field_errors", "detail"):
                    return message
                return f"{key.replace('_', ' ').capitalize()}: {message}"
        return None
    return str(value)


def api_exception_handler(exc, context):
    """The UI shows `detail` as a string, so flatten validation errors into one."""
    response = drf_exception_handler(exc, context)
    if response is not None and isinstance(exc, ValidationError):
        errors = response.data
        response.data = {
            "detail": _first_message(errors) or "Invalid request.",
            "errors": errors,  # full per-field detail, for anyone who wants it
        }
    return response