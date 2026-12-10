"""Конфигурация приложения уведомлений."""

from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    """Подключает приложение уведомлений к Django."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"
