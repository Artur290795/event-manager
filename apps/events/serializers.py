from decimal import Decimal

from rest_framework import serializers

from .models import Event, Registration, RegistrationStatus


class RegistrationResponseSerializer(serializers.ModelSerializer):
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = Registration
        fields = ("id", "status", "bonus_used", "bonus_amount", "payment_status")

    def get_payment_status(self, registration: Registration) -> str:
        if registration.status == RegistrationStatus.PENDING:
            return "awaiting_payment"
        return "paid_with_bonus" if registration.bonus_used else "free"


class CancellationResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField(help_text="После отмены: canceled.")


class ErrorResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()


class EventListSerializer(serializers.ModelSerializer):
    organizer = serializers.CharField(source="organizer.username", read_only=True)
    current_attendees = serializers.IntegerField(read_only=True)
    average_rating = serializers.FloatField(read_only=True)
    is_full = serializers.BooleanField(read_only=True)

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "start_time",
            "end_time",
            "location",
            "max_attendees",
            "price",
            "organizer",
            "status",
            "created_at",
            "updated_at",
            "current_attendees",
            "average_rating",
            "is_full",
        )


class EventCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "start_time",
            "end_time",
            "location",
            "max_attendees",
            "price",
            "status",
            "organizer",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "organizer", "created_at", "updated_at")
        extra_kwargs = {
            "price": {"min_value": Decimal("0.00")},
            "max_attendees": {"min_value": 1},
        }

    def validate(self, attrs: dict) -> dict:
        if attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError(
                {"end_time": "Окончание должно быть позже начала мероприятия."}
            )
        return attrs
