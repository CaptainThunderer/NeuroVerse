from django.urls import include, path

from . import views

urlpatterns = [
    path("accounts/", include("django_service.accounts.urls")),
    path("status/", views.status),
]
