"""Конфигурация приложения мероприятий."""

from django.apps import AppConfig


class EventsConfig(AppConfig):
    """Подключает приложение мероприятий к Django."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.events"
