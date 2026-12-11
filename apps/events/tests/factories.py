"""Фабрики тестовых пользователей и мероприятий."""

from datetime import timedelta

import factory
from django.utils import timezone

from apps.events.models import Event
from apps.users.models import User


class UserFactory(factory.django.DjangoModelFactory):
    """Создаёт пользователя с уникальным именем для тестов."""

    class Meta:
        model = User

    username = factory.Sequence(lambda number: f"user_{number}")


class EventFactory(factory.django.DjangoModelFactory):
    """Создаёт мероприятие с допустимым расписанием и организатором."""

    class Meta:
        model = Event

    title = "Встреча"
    description = "Описание"
    location = "Москва"
    start_time = factory.LazyFunction(timezone.now)
    end_time = factory.LazyAttribute(
        lambda event: event.start_time + timedelta(hours=1)
    )
    organizer = factory.SubFactory(UserFactory)
