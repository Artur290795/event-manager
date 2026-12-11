"""Атомарные операции регистрации и отмены участия."""

import logging
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.users.models import User

from .models import Event, EventStatus, Registration, RegistrationStatus

logger = logging.getLogger(__name__)


class RegistrationError(Exception):
    """Регистрация невозможна из-за состояния мероприятия или участника."""


class CancellationError(Exception):
    """Отмена регистрации невозможна."""


def _validate_registration(event: Event, user: User) -> None:
    if event.status != EventStatus.PUBLISHED or event.end_time <= timezone.now():
        raise RegistrationError("Мероприятие недоступно для регистрации.")
    if event.organizer_id == user.pk:
        raise RegistrationError("Организатор не может зарегистрироваться.")
    registrations = Registration.objects.filter(event=event)
    if (
        registrations.filter(user_id=user.pk)
        .exclude(status=RegistrationStatus.CANCELED)
        .exists()
    ):
        raise RegistrationError("Пользователь уже зарегистрирован.")
    if (
        event.max_attendees is not None
        and registrations.filter(status=RegistrationStatus.CONFIRMED).count()
        >= event.max_attendees
    ):
        raise RegistrationError("Свободных мест нет.")


def _register_free_event(event: Event, user: User) -> Registration:
    already_awarded = Registration.objects.filter(
        event=event, user_id=user.pk, organizer_bonus_awarded=True
    ).exists()
    if not already_awarded:
        organizer = (
            get_user_model().objects.select_for_update().get(pk=event.organizer_id)
        )
        organizer.bonus_balance += Decimal("5.00")
        organizer.save(update_fields=["bonus_balance"])
    return Registration.objects.create(
        user_id=user.pk,
        event=event,
        status=RegistrationStatus.CONFIRMED,
        organizer_bonus_awarded=not already_awarded,
    )


def _register_paid_event(event: Event, user: User) -> Registration:
    participant = get_user_model().objects.select_for_update().get(pk=user.pk)
    if participant.bonus_balance >= event.price:
        participant.bonus_balance -= event.price
        participant.save(update_fields=["bonus_balance"])
        return Registration.objects.create(
            user_id=user.pk,
            event=event,
            status=RegistrationStatus.CONFIRMED,
            bonus_used=True,
            bonus_amount=event.price,
        )
    return Registration.objects.create(user_id=user.pk, event=event)


class EventService:
    """Координирует регистрацию, отмену и связанные операции с бонусами."""

    @staticmethod
    @transaction.atomic
    def register_user_for_event(user: User, event_id: int) -> Registration:
        event = Event.objects.select_for_update().get(pk=event_id)
        _validate_registration(event, user)
        if event.price == 0:
            registration = _register_free_event(event, user)
        else:
            registration = _register_paid_event(event, user)
        transaction.on_commit(
            lambda: logger.info(
                "Регистрация создана: id=%s event_id=%s status=%s",
                registration.pk,
                event.pk,
                registration.status,
            )
        )
        return registration

    @staticmethod
    @transaction.atomic
    def cancel_registration(user: User, registration_id: int) -> Registration:
        event_id = Registration.objects.values_list("event_id", flat=True).get(
            pk=registration_id, user_id=user.pk
        )
        event = Event.objects.select_for_update().get(pk=event_id)
        registration = Registration.objects.select_for_update().get(
            pk=registration_id, user_id=user.pk, event_id=event.pk
        )
        if registration.status == RegistrationStatus.CANCELED:
            raise CancellationError("Регистрация уже отменена.")
        if event.start_time - timezone.now() < timedelta(days=2):
            raise CancellationError("Отмена доступна не позднее чем за 48 часов.")
        if registration.bonus_used:
            participant = get_user_model().objects.select_for_update().get(pk=user.pk)
            participant.bonus_balance += registration.bonus_amount
            participant.save(update_fields=["bonus_balance"])
        registration.status = RegistrationStatus.CANCELED
        registration.save(update_fields=["status"])
        transaction.on_commit(
            lambda: logger.info(
                "Регистрация отменена: id=%s event_id=%s", registration.pk, event.pk
            )
        )
        return registration
