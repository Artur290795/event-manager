from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import Event, EventStatus, Registration, RegistrationStatus, Review
from .services import EventService, RegistrationError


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


@pytest.mark.django_db
def test_free_registration_awards_once_after_cancellation(event):
    event.status = EventStatus.PUBLISHED
    event.save()
    user = get_user_model().objects.create_user(username="participant")
    first = EventService.register_user_for_event(user, event.pk)
    first.status = RegistrationStatus.CANCELED
    first.save()
    second = EventService.register_user_for_event(user, event.pk)
    event.organizer.refresh_from_db()
    assert first.organizer_bonus_awarded and not second.organizer_bonus_awarded
    assert event.organizer.bonus_balance == Decimal("5.00")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "balance,expected",
    [("10.00", RegistrationStatus.CONFIRMED), ("9.00", RegistrationStatus.PENDING)],
)
def test_paid_registration(event, balance, expected):
    event.status = EventStatus.PUBLISHED
    event.price = Decimal("10.00")
    event.save()
    user = get_user_model().objects.create_user(
        username="participant", bonus_balance=Decimal(balance)
    )
    registration = EventService.register_user_for_event(user, event.pk)
    user.refresh_from_db()
    assert registration.status == expected
    assert registration.bonus_amount == (
        Decimal("10.00")
        if expected == RegistrationStatus.CONFIRMED
        else Decimal("0.00")
    )
    assert user.bonus_balance == (
        Decimal("0.00")
        if expected == RegistrationStatus.CONFIRMED
        else Decimal(balance)
    )


@pytest.mark.django_db
def test_rejects_organizer_duplicate_and_full_event(event):
    event.status = EventStatus.PUBLISHED
    event.max_attendees = 1
    event.save()
    user = get_user_model().objects.create_user(username="participant")
    other = get_user_model().objects.create_user(username="other")
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(event.organizer, event.pk)
    EventService.register_user_for_event(user, event.pk)
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(user, event.pk)
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(other, event.pk)


@pytest.mark.django_db(transaction=True)
def test_concurrent_registration_for_last_place():
    user_model = get_user_model()
    organizer = user_model.objects.create_user(username="owner")
    users = [user_model.objects.create_user(username=f"user{i}") for i in range(2)]
    now = timezone.now()
    event = Event.objects.create(
        title="Event",
        description="Description",
        location="Address",
        organizer=organizer,
        start_time=now,
        end_time=now + timedelta(hours=1),
        status=EventStatus.PUBLISHED,
        max_attendees=1,
    )
    barrier = Barrier(2)

    def register(user):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                EventService.register_user_for_event(user, event.pk)
                return "confirmed"
            except RegistrationError:
                return "rejected"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(register, users))
    assert sorted(results) == ["confirmed", "rejected"]
    assert (
        Registration.objects.filter(
            event=event, status=RegistrationStatus.CONFIRMED
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_registration_endpoint_requires_authentication(event):
    response = APIClient().post(f"/api/events/{event.pk}/register/")
    assert response.status_code == 401
    assert not Registration.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "price,balance,payment,status_value",
    [
        ("0.00", "0.00", "free", "confirmed"),
        ("10.00", "10.00", "paid_with_bonus", "confirmed"),
        ("10.00", "0.00", "awaiting_payment", "pending"),
    ],
)
def test_registration_endpoint_with_jwt(event, price, balance, payment, status_value):
    event.status = EventStatus.PUBLISHED
    event.price = Decimal(price)
    event.save()
    user = get_user_model().objects.create_user(
        username="participant", bonus_balance=Decimal(balance)
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    response = client.post(f"/api/events/{event.pk}/register/")
    assert response.status_code == 201
    assert response.data["status"] == status_value
    assert response.data["payment_status"] == payment
    assert Registration.objects.get(pk=response.data["id"]).user_id == user.pk


@pytest.mark.django_db
def test_registration_endpoint_errors(event):
    user = get_user_model().objects.create_user(username="participant")
    client = APIClient()
    client.force_authenticate(user)
    assert client.post("/api/events/999999/register/").status_code == 404
    assert client.post(f"/api/events/{event.pk}/register/").status_code == 400
