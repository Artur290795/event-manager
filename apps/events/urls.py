from django.urls import path

from .views import EventRegistrationView

urlpatterns = [
    path(
        "events/<int:event_id>/register/",
        EventRegistrationView.as_view(),
        name="event-register",
    ),
]
