from rest_framework.views import exception_handler as default_handler


def exception_handler(exc, context):
    response = default_handler(exc, context)
    if response is not None:
        response.data = {"error": {"status": response.status_code, "details": response.data}}
        if response.status_code == 429:
            response.data["error"]["retry_after"] = max(1, int(getattr(exc, "wait", 60) or 60))
    return response
