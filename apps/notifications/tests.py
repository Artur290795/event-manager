"""Проверки напоминаний и защиты от повторной отправки."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone

from apps.events.models import EventStatus, Registration, RegistrationStatus
from apps.events.tests.factories import EventFactory, UserFactory

from .models import ReminderLog
from .tasks import send_event_reminders


@pytest.mark.django_db
def test_reminders_cover_boundaries_catchup_and_only_confirmed(capsys):
    now = timezone.now()
    user = UserFactory(email="user@example.com")
    cases = [
        ("24h", 24, EventStatus.PUBLISHED),
        ("25h", 25, EventStatus.PUBLISHED),
        ("late", 1, EventStatus.PUBLISHED),
        ("draft", 24, EventStatus.DRAFT),
        ("past", -1, EventStatus.PUBLISHED),
    ]
    events = {}
    for title, hours, status in cases:
        event = EventFactory(
            title=title, start_time=now + timedelta(hours=hours), status=status
        )
        events[title] = event
        Registration.objects.create(
            event=event, user=user, status=RegistrationStatus.CONFIRMED
        )
    pending = UserFactory(email="pending@example.com")
    Registration.objects.create(
        event=events["24h"], user=pending, status=RegistrationStatus.PENDING
    )
    with patch("apps.notifications.tasks.timezone.now", return_value=now):
        send_event_reminders()
        send_event_reminders()
    output = capsys.readouterr().out
    assert output.count("Notify ") == 2
    assert "about 24h" in output and "about late" in output
    assert set(ReminderLog.objects.values_list("event_id", flat=True)) == {
        events["24h"].pk,
        events["late"].pk,
    }


@pytest.mark.django_db
def test_late_registration_and_reregistration(capsys):
    now = timezone.now()
    event = EventFactory(
        start_time=now + timedelta(hours=2), status=EventStatus.PUBLISHED
    )
    first, late = UserFactory.create_batch(2)
    registration = Registration.objects.create(
        user=first, event=event, status=RegistrationStatus.CONFIRMED
    )
    with patch("apps.notifications.tasks.timezone.now", return_value=now):
        send_event_reminders()
        registration.status = RegistrationStatus.CANCELED
        registration.save(update_fields=["status"])
        Registration.objects.create(
            user=first, event=event, status=RegistrationStatus.CONFIRMED
        )
        Registration.objects.create(
            user=late, event=event, status=RegistrationStatus.CONFIRMED
        )
        send_event_reminders()
    assert capsys.readouterr().out.count("Notify ") == 2
    assert ReminderLog.objects.filter(event=event).count() == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        ReminderLog.objects.create(user=first, event=event)


@pytest.mark.django_db(transaction=True)
def test_concurrent_reminder_tasks_do_not_duplicate(capsys):
    event = EventFactory(
        start_time=timezone.now() + timedelta(hours=24), status=EventStatus.PUBLISHED
    )
    user = UserFactory()
    Registration.objects.create(
        user=user, event=event, status=RegistrationStatus.CONFIRMED
    )
    barrier = Barrier(2)

    def run():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            send_event_reminders()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run(), range(2)))
    assert ReminderLog.objects.filter(event=event, user=user).count() == 1
    assert capsys.readouterr().out.count("Notify ") == 1
