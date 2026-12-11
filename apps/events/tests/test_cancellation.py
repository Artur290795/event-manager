"""Проверки отмены регистрации и возврата бонусов."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events.models import Registration, RegistrationStatus
from apps.events.services import CancellationError, EventService

from .factories import EventFactory, UserFactory


@pytest.mark.django_db
def test_refund_uses_original_amount_and_prevents_repeat():
    user = UserFactory(bonus_balance=Decimal("10.00"))
    event = EventFactory(
        start_time=timezone.now() + timedelta(days=3), price=Decimal("90.00")
    )
    registration = Registration.objects.create(
        user=user,
        event=event,
        status=RegistrationStatus.CONFIRMED,
        bonus_used=True,
        bonus_amount=Decimal("25.00"),
    )
    result = EventService.cancel_registration(user, registration.pk)
    user.refresh_from_db()
    assert result.status == RegistrationStatus.CANCELED
    assert user.bonus_balance == Decimal("35.00")
    with pytest.raises(CancellationError):
        EventService.cancel_registration(user, registration.pk)
    user.refresh_from_db()
    assert user.bonus_balance == Decimal("35.00")


@pytest.mark.django_db
@pytest.mark.parametrize("seconds,allowed", [(0, True), (1, False)])
def test_cancellation_deadline(seconds, allowed):
    now = timezone.now()
    user = UserFactory()
    event = EventFactory(start_time=now + timedelta(days=2))
    registration = Registration.objects.create(user=user, event=event)
    with patch(
        "apps.events.services.timezone.now",
        return_value=now + timedelta(seconds=seconds),
    ):
        if allowed:
            assert (
                EventService.cancel_registration(user, registration.pk).status
                == RegistrationStatus.CANCELED
            )
        else:
            with pytest.raises(CancellationError):
                EventService.cancel_registration(user, registration.pk)


@pytest.mark.django_db
def test_cancellation_api_access_and_free_registration():
    user, other = UserFactory.create_batch(2)
    organizer = UserFactory(bonus_balance=Decimal("5.00"))
    event = EventFactory(
        start_time=timezone.now() + timedelta(days=3), organizer=organizer
    )
    registration = Registration.objects.create(
        user=user, event=event, status=RegistrationStatus.CONFIRMED
    )
    client = APIClient()
    url = f"/api/registrations/{registration.pk}/cancel/"
    assert client.post(url).status_code == 401
    client.force_authenticate(other)
    assert client.post(url).status_code == 404
    client.force_authenticate(user)
    assert client.post(url).status_code == 200
    assert client.post(url).status_code == 400
    event.organizer.refresh_from_db()
    assert event.organizer.bonus_balance == Decimal("5.00")


@pytest.mark.django_db(transaction=True)
def test_concurrent_cancellation_refunds_once():
    user = UserFactory()
    event = EventFactory(start_time=timezone.now() + timedelta(days=3))
    registration = Registration.objects.create(
        user=user,
        event=event,
        status=RegistrationStatus.CONFIRMED,
        bonus_used=True,
        bonus_amount=Decimal("25.00"),
    )
    barrier = Barrier(2)

    def cancel():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                EventService.cancel_registration(user, registration.pk)
                return "canceled"
            except CancellationError:
                return "rejected"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: cancel(), range(2)))
    user.refresh_from_db()
    assert sorted(results) == ["canceled", "rejected"]
    assert user.bonus_balance == Decimal("25.00")
