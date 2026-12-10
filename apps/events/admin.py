"""Регистрация моделей мероприятий в административном интерфейсе."""

from django.contrib import admin

from .models import Event, Registration, Review

admin.site.register((Event, Registration, Review))
