from django.urls import include, path

urlpatterns = [
    path("gate/", include("gate.urls")),
]
