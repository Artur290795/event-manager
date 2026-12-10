"""Модель пользователя с бонусным балансом."""

from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Пользователь Django с балансом бонусов и необязательным телефоном."""

    bonus_balance = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    phone_number = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(bonus_balance__gte=0), name="user_bonus_nonnegative"
            )
        ]
