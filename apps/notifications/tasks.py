"""Периодическая отправка напоминаний и защита от повторов."""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.events.models import Event, EventStatus, Registration, RegistrationStatus

from .models import ReminderLog

logger = logging.getLogger(__name__)


def _send_event_reminders(event_id: int) -> None:
    with transaction.atomic():
        event = Event.objects.select_for_update().filter(pk=event_id).first()
        now = timezone.now()
        if (
            event is None
            or event.status != EventStatus.PUBLISHED
            or not now < event.start_time < now + timedelta(hours=25)
        ):
            return
        registrations = Registration.objects.filter(
            event=event,
            status=RegistrationStatus.CONFIRMED,
        ).select_related("user")
        for registration in registrations:
            _, created = ReminderLog.objects.get_or_create(
                user_id=registration.user_id, event=event
            )
            if created:
                print(f"Notify {registration.user.email} about {event.title}")


@shared_task
def send_event_reminders() -> None:
    """Отправить подходящие напоминания, включая пропущенные после простоя."""
    logger.info("Проверка напоминаний начата")
    now = timezone.now()
    event_ids = (
        Event.objects.filter(
            status=EventStatus.PUBLISHED,
            start_time__gt=now,
            start_time__lt=now + timedelta(hours=25),
        )
        .values_list("pk", flat=True)
        .order_by("pk")
    )
    count = 0
    try:
        for event_id in event_ids.iterator():
            _send_event_reminders(event_id)
            count += 1
    except Exception:
        logger.exception("Ошибка проверки напоминаний")
        raise
    logger.info("Проверка напоминаний завершена: мероприятий=%s", count)
