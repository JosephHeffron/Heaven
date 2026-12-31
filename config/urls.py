from django.urls import include, path
from django.utils.module_loading import import_string

from config import project
from core import views

urlpatterns = [
    path("", import_string(project.HOME), name="home"),
    path("health/", views.health, name="health"),
    path("history/", views.history, name="history"),
    path("account/", include("accounts.urls")),
    *[path(address, include(module)) for address, module in project.URLS],
]
