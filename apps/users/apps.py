"""Конфигурация приложения пользователей."""

from django.apps import AppConfig


class UsersConfig(AppConfig):
    """Подключает приложение пользователей к Django."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"
