"""Настройка пользователя в административном интерфейсе."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Добавляет телефон и баланс к стандартной форме пользователя."""

    fieldsets = (
        *(UserAdmin.fieldsets or ()),
        ("Дополнительно", {"fields": ("phone_number", "bonus_balance")}),
    )
