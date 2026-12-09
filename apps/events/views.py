from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Event
from .selectors import get_active_events
from .serializers import EventListSerializer, RegistrationResponseSerializer
from .services import EventService, RegistrationError


class EventListView(APIView):
    permission_classes = (AllowAny,)

    def get(self, request) -> Response:
        return Response(EventListSerializer(get_active_events(), many=True).data)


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
