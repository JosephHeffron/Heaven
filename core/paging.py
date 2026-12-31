from django.core.paginator import Paginator


def page_of(request, rows, size=50):
    """One page of a list. A page number that makes no sense gives the nearest one that does."""
    return Paginator(rows, size).get_page(request.GET.get("page"))
