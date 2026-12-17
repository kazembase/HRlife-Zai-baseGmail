from django.urls import include, path

from recruitment import views

urlpatterns = [
    path("", views.shell),
    path("api/v1/", include("recruitment.urls")),
]
