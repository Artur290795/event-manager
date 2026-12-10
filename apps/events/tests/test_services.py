"""Проверки сервиса регистрации и конкурентного доступа."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import close_old_connections
from django.utils import timezone

from ..models import EventStatus, Registration, RegistrationStatus
from ..services import EventService, RegistrationError
from .factories import EventFactory, UserFactory


@pytest.mark.django_db
@pytest.mark.parametrize("event_kind", ["draft", "expired"])
def test_registration_rejects_unavailable_event(event_kind):
    now = timezone.now()
    if event_kind == "draft":
        event = EventFactory(status=EventStatus.DRAFT)
    else:
        event = EventFactory(
            status=EventStatus.PUBLISHED,
            start_time=now - timedelta(hours=2),
            end_time=now - timedelta(hours=1),
        )
    user = UserFactory(bonus_balance=Decimal("20.00"))
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(user, event.pk)
    user.refresh_from_db()
    assert user.bonus_balance == Decimal("20.00")
    assert not Registration.objects.filter(event=event, user=user).exists()


@pytest.mark.django_db
def test_unlimited_event_accepts_multiple_participants():
    event = EventFactory(status=EventStatus.PUBLISHED, max_attendees=None)
    for user in UserFactory.create_batch(3):
        assert (
            EventService.register_user_for_event(user, event.pk).status
            == RegistrationStatus.CONFIRMED
        )
    assert (
        Registration.objects.filter(
            event=event, status=RegistrationStatus.CONFIRMED
        ).count()
        == 3
    )


@pytest.mark.django_db
def test_failure_after_bonus_debit_rolls_back():
    event = EventFactory(status=EventStatus.PUBLISHED, price=Decimal("10.00"))
    user = UserFactory(bonus_balance=Decimal("10.00"))
    with (
        patch.object(
            Registration.objects, "create", side_effect=RuntimeError("failure")
        ),
        pytest.raises(RuntimeError, match="failure"),
    ):
        EventService.register_user_for_event(user, event.pk)
    user.refresh_from_db()
    assert user.bonus_balance == Decimal("10.00")
    assert not Registration.objects.filter(user=user, event=event).exists()


@pytest.mark.django_db
def test_registration_log_is_emitted_after_commit(django_capture_on_commit_callbacks):
    event = EventFactory(status=EventStatus.PUBLISHED)
    user = UserFactory()
    with patch("apps.events.services.logger.info") as log:
        with django_capture_on_commit_callbacks(execute=True):
            registration = EventService.register_user_for_event(user, event.pk)
            log.assert_not_called()
        log.assert_called_once_with(
            "Регистрация создана: id=%s event_id=%s status=%s",
            registration.pk,
            event.pk,
            registration.status,
        )


@pytest.mark.django_db(transaction=True)
def test_concurrent_registrations_share_one_bonus_balance():
    user = UserFactory(bonus_balance=Decimal("10.00"))
    events = [
        EventFactory(status=EventStatus.PUBLISHED, price=Decimal("10.00"))
        for _ in range(2)
    ]
    barrier = Barrier(2)

    def register(event):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return EventService.register_user_for_event(user, event.pk).status
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(register, events))
    user.refresh_from_db()
    assert sorted(statuses) == sorted(
        [RegistrationStatus.CONFIRMED, RegistrationStatus.PENDING]
    )
    assert user.bonus_balance == Decimal("0.00")
    assert (
        Registration.objects.filter(
            user=user, bonus_used=True, bonus_amount=Decimal("10.00")
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_free_registration_awards_once_after_cancellation(event):
    event.status = EventStatus.PUBLISHED
    event.save()
    user = UserFactory()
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
    user = UserFactory(bonus_balance=Decimal(balance))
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
def test_pending_registration_does_not_reserve_last_place():
    event = EventFactory(
        status=EventStatus.PUBLISHED, price=Decimal("10.00"), max_attendees=1
    )
    waiting_user = UserFactory(bonus_balance=Decimal("0.00"))
    paying_user = UserFactory(bonus_balance=Decimal("10.00"))

    waiting = EventService.register_user_for_event(waiting_user, event.pk)
    confirmed = EventService.register_user_for_event(paying_user, event.pk)

    assert waiting.status == RegistrationStatus.PENDING
    assert confirmed.status == RegistrationStatus.CONFIRMED
    assert (
        Registration.objects.filter(
            event=event, status=RegistrationStatus.CONFIRMED
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_rejects_organizer_duplicate_and_full_event(event):
    event.status = EventStatus.PUBLISHED
    event.max_attendees = 1
    event.save()
    user = UserFactory()
    other = UserFactory()
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(event.organizer, event.pk)
    EventService.register_user_for_event(user, event.pk)
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(user, event.pk)
    with pytest.raises(RegistrationError):
        EventService.register_user_for_event(other, event.pk)


@pytest.mark.django_db(transaction=True)
def test_concurrent_registration_for_last_place():
    users = UserFactory.create_batch(2)
    event = EventFactory(status=EventStatus.PUBLISHED, max_attendees=1)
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
