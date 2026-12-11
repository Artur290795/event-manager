"""Модель учёта отправленных напоминаний."""

from django.conf import settings
from django.db import models


class ReminderLog(models.Model):
    """Фиксирует напоминание пользователю о конкретном мероприятии."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event = models.ForeignKey("events.Event", on_delete=models.CASCADE)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "event"), name="unique_user_event_reminder"
            )
        ]

    def __str__(self) -> str:
        return f"Напоминание {self.pk}"
