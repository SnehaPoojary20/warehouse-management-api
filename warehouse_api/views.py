from django.http import JsonResponse


def health(request):
    """Unauthenticated readiness check used by the evaluator and the host."""
    return JsonResponse({"status": "ok"})

   