"""Сериализаторы профиля и истории регистраций пользователя."""

from typing import Any, cast

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.events.models import Registration

from .models import User


class ProfileRegistrationSerializer(serializers.ModelSerializer):
    """Выводит регистрацию и название связанного мероприятия."""

    event_title = serializers.CharField(source="event.title", read_only=True)

    class Meta:
        model = Registration
        fields = (
            "id",
            "event",
            "event_title",
            "registered_at",
            "status",
            "bonus_used",
            "bonus_amount",
        )


class ProfileSerializer(serializers.ModelSerializer):
    """Формирует профиль пользователя и последние десять регистраций."""

    registrations = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "phone_number",
            "bonus_balance",
            "registrations",
        )

    @extend_schema_field(ProfileRegistrationSerializer(many=True))
    def get_registrations(self, user: User) -> list[dict[str, Any]]:
        registrations = user.registrations.select_related("event").order_by(
            "-registered_at", "-pk"
        )[:10]
        return cast(
            list[dict[str, Any]],
            ProfileRegistrationSerializer(registrations, many=True).data,
        )
