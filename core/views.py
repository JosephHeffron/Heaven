from django.db import connection
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe

from core.access import ADMIN, PUBLIC, access, before_two_step
from core.models import Event
from core.paging import page_of


@access(PUBLIC)
@before_two_step
@require_safe
def health(request):
    """For the container and for monitoring: is the database there?"""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


@access(PUBLIC)
@require_safe
def home(request):
    return render(request, "home.html")


@access(ADMIN)
@require_safe
def history(request):
    page = page_of(request, Event.objects.select_related("who"))
    return render(request, "history.html", {"page": page})
