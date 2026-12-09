from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Event, EventStatus, Registration, RegistrationStatus, Review


@pytest.mark.django_db
def test_event_defaults_and_relationships():
    user = get_user_model().objects.create_user(username="organizer")
    now = timezone.now()
    event = Event.objects.create(
        title="Встреча",
        description="Описание",
        start_time=now,
        end_time=now + timedelta(hours=1),
        location="Москва",
        organizer=user,
    )
    registration = Registration.objects.create(event=event, user=user)

    assert event.price == Decimal("0.00")
    assert event.max_attendees is None
    assert event.status == EventStatus.DRAFT
    assert registration.status == RegistrationStatus.PENDING
    assert not registration.bonus_used
    assert user.organized_events.get() == event


@pytest.mark.django_db
@pytest.mark.parametrize("rating", [0, 6])
def test_review_rating_constraint(rating):
    user = get_user_model().objects.create_user(username="reviewer")
    now = timezone.now()
    event = Event.objects.create(
        title="Встреча",
        description="Описание",
        start_time=now,
        end_time=now + timedelta(hours=1),
        location="Москва",
        organizer=user,
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        Review.objects.create(user=user, event=event, rating=rating, text="Отзыв")


@pytest.fixture
def event(db):
    user = get_user_model().objects.create_user(username="owner")
    now = timezone.now()
    return Event.objects.create(
        title="Встреча",
        description="Описание",
        start_time=now,
        end_time=now + timedelta(hours=1),
        location="Москва",
        organizer=user,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,value",
    [("price", -1), ("max_attendees", 0), ("max_attendees", -1), ("status", "invalid")],
)
def test_invalid_event_values_are_rejected(event, field, value):
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.filter(pk=event.pk).update(**{field: value})


@pytest.mark.django_db
def test_event_end_must_be_after_start(event):
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.filter(pk=event.pk).update(end_time=event.start_time)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "status",
    [
        RegistrationStatus.PENDING,
        RegistrationStatus.CONFIRMED,
        RegistrationStatus.ATTENDED,
    ],
)
def test_only_one_non_canceled_registration(event, status):
    user = event.organizer
    Registration.objects.create(
        event=event, user=user, status=RegistrationStatus.CANCELED
    )
    Registration.objects.create(event=event, user=user, status=status)
    with pytest.raises(IntegrityError), transaction.atomic():
        Registration.objects.create(event=event, user=user)


@pytest.mark.django_db
@pytest.mark.parametrize("values", [{"status": "invalid"}, {"bonus_amount": -1}])
def test_registration_constraints(event, values):
    with pytest.raises(IntegrityError), transaction.atomic():
        Registration.objects.create(event=event, user=event.organizer, **values)


@pytest.mark.django_db
def test_only_one_review_per_user_and_event(event):
    Review.objects.create(event=event, user=event.organizer, rating=5, text="Отзыв")
    with pytest.raises(IntegrityError), transaction.atomic():
        Review.objects.create(event=event, user=event.organizer, rating=4, text="Отзыв")
