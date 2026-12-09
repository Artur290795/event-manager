from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import close_old_connections

from ..models import EventStatus, Registration, RegistrationStatus
from ..services import EventService, RegistrationError
from .factories import EventFactory, UserFactory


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
