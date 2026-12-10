"""Проверки API мероприятий и регистраций."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from ..models import Event, EventStatus, Registration, RegistrationStatus, Review
from .factories import EventFactory, UserFactory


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
    user = UserFactory(bonus_balance=Decimal(balance))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    response = client.post(f"/api/events/{event.pk}/register/")
    assert response.status_code == 201
    assert response.data["status"] == status_value
    assert response.data["payment_status"] == payment
    assert Registration.objects.get(pk=response.data["id"]).user_id == user.pk


@pytest.mark.django_db
def test_registration_endpoint_errors(event):
    user = UserFactory()
    client = APIClient()
    client.force_authenticate(user)
    assert client.post("/api/events/999999/register/").status_code == 404
    assert client.post(f"/api/events/{event.pk}/register/").status_code == 400


@pytest.mark.django_db
def test_event_list_aggregates_and_query_count(event, django_assert_num_queries):
    now = timezone.now()
    event.status = EventStatus.PUBLISHED
    event.max_attendees = 2
    event.save()
    users = UserFactory.create_batch(3)
    for user in users[:2]:
        Registration.objects.create(
            event=event, user=user, status=RegistrationStatus.CONFIRMED
        )
    Registration.objects.create(
        event=event, user=users[2], status=RegistrationStatus.PENDING
    )
    for user, rating in zip(users, [1, 5, 5], strict=True):
        Review.objects.create(event=event, user=user, rating=rating, text="Отзыв")
    empty = EventFactory(
        title="Без ограничений",
        description="",
        start_time=now,
        end_time=now + timedelta(hours=1),
        location="",
        organizer=event.organizer,
        status=EventStatus.PUBLISHED,
    )
    EventFactory(
        title="Черновик",
        description="",
        start_time=now,
        end_time=now + timedelta(hours=1),
        location="",
        organizer=event.organizer,
    )
    EventFactory(
        title="Прошедшее",
        description="",
        start_time=now - timedelta(hours=2),
        end_time=now - timedelta(hours=1),
        location="",
        organizer=event.organizer,
        status=EventStatus.PUBLISHED,
    )

    with django_assert_num_queries(2):
        response = APIClient().get("/api/events/")
        rows = response.json()

    assert response.status_code == 200
    by_id = {row["id"]: row for row in rows}
    assert set(by_id) == {event.pk, empty.pk}
    assert by_id[event.pk]["current_attendees"] == 2
    assert by_id[event.pk]["average_rating"] == pytest.approx(11 / 3)
    assert by_id[event.pk]["is_full"] is True
    assert by_id[empty.pk]["current_attendees"] == 0
    assert by_id[empty.pk]["average_rating"] == 0
    assert by_id[empty.pk]["is_full"] is False


@pytest.mark.django_db
def test_create_event_requires_authentication():
    response = APIClient().post("/api/events/", {}, format="json")
    assert response.status_code == 401
    assert not Event.objects.exists()


@pytest.mark.django_db
def test_create_event_uses_authenticated_organizer():
    user = UserFactory()
    other = UserFactory()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    now = timezone.now()
    response = client.post(
        "/api/events/",
        {
            "title": "Встреча",
            "description": "Описание",
            "location": "Москва",
            "start_time": now.isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
            "organizer": other.pk,
        },
        format="json",
    )
    assert response.status_code == 201
    event = Event.objects.get(pk=response.data["id"])
    assert event.organizer_id == user.pk
    assert event.status == EventStatus.DRAFT
    assert event.price == Decimal("0.00")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "invalid,field",
    [
        ({"price": "-1.00"}, "price"),
        ({"max_attendees": 0}, "max_attendees"),
        ({"status": "invalid"}, "status"),
        ({"end_time": "2026-01-01T10:00:00Z"}, "end_time"),
    ],
)
def test_create_event_rejects_invalid_input(invalid, field):
    user = UserFactory()
    client = APIClient()
    client.force_authenticate(user)
    data = {
        "title": "Event",
        "description": "Description",
        "location": "Address",
        "start_time": "2026-01-01T10:00:00Z",
        "end_time": "2026-01-01T11:00:00Z",
    }
    data.update(invalid)
    response = client.post("/api/events/", data, format="json")
    assert response.status_code == 400
    assert field in response.data
    assert not Event.objects.exists()
