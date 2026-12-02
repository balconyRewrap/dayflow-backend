from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "Refresh the current state and try again."


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    details = response.data
    single_detail = isinstance(details, dict) and "detail" in details
    code = (
        getattr(details["detail"], "code", "error")
        if single_detail
        else "invalid_input"
    )
    response.data = {
        "code": code,
        "message": str(details["detail"])
        if single_detail
        else "Check the submitted fields.",
        "request_id": context["request"].request_id,
    }
    if not single_detail:
        response.data["field_errors"] = details
    if response.status_code in {429, 502, 503, 504}:
        response.data["retryable"] = True
    return response
