"""HTTP-представления мероприятий и регистраций."""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Event, Registration
from .selectors import get_active_events
from .serializers import (
    CancellationResponseSerializer,
    ErrorResponseSerializer,
    EventCreateSerializer,
    EventListSerializer,
    RegistrationResponseSerializer,
)
from .services import CancellationError, EventService, RegistrationError


class EventListView(APIView):
    """Возвращает список мероприятий и создаёт новые для авторизованных."""

    authentication_classes = (JWTAuthentication, SessionAuthentication)

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "POST" else [AllowAny()]

    @extend_schema(
        responses=EventListSerializer(many=True), summary="Список мероприятий"
    )
    def get(self, request) -> Response:
        return Response(EventListSerializer(get_active_events(), many=True).data)

    @extend_schema(
        request=EventCreateSerializer,
        responses={
            201: EventCreateSerializer,
            400: OpenApiResponse(description="Ошибки валидации полей"),
            401: ErrorResponseSerializer,
        },
        summary="Создать мероприятие",
    )
    def post(self, request) -> Response:
        serializer = EventCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(organizer=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class EventRegistrationView(APIView):
    """Регистрирует текущего пользователя на мероприятие."""

    authentication_classes = (JWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        request=None,
        responses={
            201: RegistrationResponseSerializer,
            400: ErrorResponseSerializer,
            401: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
        },
        summary="Зарегистрироваться на мероприятие",
    )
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


class RegistrationCancellationView(APIView):
    """Отменяет регистрацию текущего пользователя."""

    authentication_classes = (JWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        request=None,
        responses={
            200: CancellationResponseSerializer,
            400: ErrorResponseSerializer,
            401: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
        },
        summary="Отменить регистрацию",
    )
    def post(self, request, registration_id: int) -> Response:
        try:
            registration = EventService.cancel_registration(
                request.user, registration_id
            )
        except Registration.DoesNotExist as exc:
            raise NotFound("Регистрация не найдена.") from exc
        except CancellationError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response({"id": registration.pk, "status": registration.status})
