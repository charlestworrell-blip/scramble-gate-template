from django.urls import path

from . import views

urlpatterns = [
    path("verify", views.verify, name="gate-verify"),
    path("reveal", views.reveal, name="gate-reveal"),
]
