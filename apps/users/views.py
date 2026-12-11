"""HTTP-представление профиля текущего пользователя."""

from drf_spectacular.utils import extend_schema
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.events.serializers import ErrorResponseSerializer

from .serializers import ProfileSerializer


class ProfileView(APIView):
    """Возвращает профиль авторизованного пользователя."""

    authentication_classes = (JWTAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        responses={200: ProfileSerializer, 401: ErrorResponseSerializer},
        summary="Мой профиль",
    )
    def get(self, request) -> Response:
        return Response(ProfileSerializer(request.user).data)
