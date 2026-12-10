"""Выборки мероприятий с вычисляемыми показателями."""

from django.db.models import (
    Avg,
    BooleanField,
    Case,
    Count,
    F,
    FloatField,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Event, EventStatus, RegistrationStatus, Review


def get_active_events() -> QuerySet[Event]:
    ratings = (
        Review.objects.filter(event_id=OuterRef("pk"))
        .order_by()
        .values("event_id")
        .annotate(average=Avg("rating"))
        .values("average")
    )
    return (
        Event.objects.filter(status=EventStatus.PUBLISHED, end_time__gt=timezone.now())
        .annotate(
            current_attendees=Count(
                "registrations",
                filter=Q(registrations__status=RegistrationStatus.CONFIRMED),
            ),
            average_rating=Coalesce(
                Subquery(ratings, output_field=FloatField()), Value(0.0)
            ),
        )
        .annotate(
            is_full=Case(
                When(max_attendees__isnull=True, then=Value(False)),
                When(current_attendees__gte=F("max_attendees"), then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            )
        )
        .prefetch_related("organizer")
        .order_by("start_time", "pk")
    )
