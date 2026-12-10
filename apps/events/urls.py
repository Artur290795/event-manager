"""Маршруты API мероприятий и регистраций."""

from django.urls import path

from .views import EventListView, EventRegistrationView, RegistrationCancellationView

urlpatterns = [
    path("events/", EventListView.as_view(), name="event-list"),
    path(
        "registrations/<int:registration_id>/cancel/",
        RegistrationCancellationView.as_view(),
        name="registration-cancel",
    ),
    path(
        "events/<int:event_id>/register/",
        EventRegistrationView.as_view(),
        name="event-register",
    ),
]
