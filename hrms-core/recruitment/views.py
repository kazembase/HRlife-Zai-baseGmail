from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@require_GET
@never_cache
def shell(request):
    return render(request, "recruitment/app.html")


@require_GET
def careers(request):
    """Public careers portal (no auth; job data is fetched live from the public API)."""
    return render(request, "recruitment/careers.html")
