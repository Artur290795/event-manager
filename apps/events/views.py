from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Event, Registration, RegistrationStatus
from .services import EventService, RegistrationError


class RegistrationResponseSerializer(serializers.ModelSerializer):
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = Registration
        fields = ("id", "status", "bonus_used", "bonus_amount", "payment_status")

    def get_payment_status(self, registration: Registration) -> str:
        if registration.status == RegistrationStatus.PENDING:
            return "awaiting_payment"
        return "paid_with_bonus" if registration.bonus_used else "free"


class EventRegistrationView(APIView):
    authentication_classes = (JWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def post(self, request, event_id: int) -> Response:
        try:
            registration = EventService.register_user_for_event(request.user, event_id)
        except Event.DoesNotExist as exc:
            raise NotFound("Мероприятие не найдено.") from exc
        except RegistrationError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response(
            RegistrationResponseSerializer(registration).data,
            status=status.HTTP_201_CREATED,
        )
