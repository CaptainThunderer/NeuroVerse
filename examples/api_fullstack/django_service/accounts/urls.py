from django.urls import path, re_path

from . import views

urlpatterns = [
    path("<int:pk>/", views.detail),
    re_path(r"^login/$", views.login),
]
