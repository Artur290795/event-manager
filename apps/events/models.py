"""Модели мероприятий, регистраций и отзывов."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class EventStatus(models.TextChoices):
    """Допустимые состояния мероприятия."""

    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CANCELED = "canceled", "Canceled"
    COMPLETED = "completed", "Completed"


class RegistrationStatus(models.TextChoices):
    """Допустимые состояния регистрации участника."""

    PENDING = "pending", "Pending"
    CONFIRMED = "confirmed", "Confirmed"
    CANCELED = "canceled", "Canceled"
    ATTENDED = "attended", "Attended"


class Event(models.Model):
    """Мероприятие с организатором, расписанием и условиями участия."""

    title = models.CharField(max_length=255)
    description = models.TextField()
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    location = models.CharField(max_length=255)
    max_attendees = models.IntegerField(null=True, blank=True)
    price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organized_events",
    )
    status = models.CharField(
        max_length=16, choices=EventStatus.choices, default=EventStatus.DRAFT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_time__gt=models.F("start_time")),
                name="event_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0), name="event_price_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(max_attendees__isnull=True) | Q(max_attendees__gt=0),
                name="event_capacity_positive",
            ),
            models.CheckConstraint(
                condition=Q(status__in=EventStatus.values), name="event_status_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.title


class Registration(models.Model):
    """Регистрация пользователя и сведения об оплате бонусами."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="registrations"
    )
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="registrations"
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=16,
        choices=RegistrationStatus.choices,
        default=RegistrationStatus.PENDING,
    )
    bonus_used = models.BooleanField(default=False)
    organizer_bonus_awarded = models.BooleanField(default=False)
    bonus_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=RegistrationStatus.values),
                name="registration_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(bonus_amount__gte=0), name="registration_bonus_nonnegative"
            ),
            models.UniqueConstraint(
                fields=("user", "event"),
                condition=~Q(status=RegistrationStatus.CANCELED),
                name="unique_non_canceled_registration",
            ),
        ]

    def __str__(self) -> str:
        return f"Регистрация {self.pk}"


class Review(models.Model):
    """Отзыв пользователя с оценкой мероприятия от одного до пяти."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews"
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="reviews")
    rating = models.IntegerField()
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(rating__gte=1, rating__lte=5), name="review_rating_1_to_5"
            ),
            models.UniqueConstraint(
                fields=("user", "event"), name="unique_user_event_review"
            ),
        ]

    def __str__(self) -> str:
        return f"Отзыв {self.pk}"
