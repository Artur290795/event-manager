"""Проверки пользователя, профиля, авторизации и схемы API."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.events.models import Registration
from apps.events.tests.factories import EventFactory, UserFactory


@pytest.mark.django_db
def test_user_defaults_and_optional_phone():
    user_model = get_user_model()
    first = user_model.objects.create_user(username="first", password="password")
    second = user_model.objects.create_user(username="second", password="password")

    assert first.bonus_balance == Decimal("0.00")
    assert first.phone_number is None
    assert second.phone_number is None


@pytest.mark.django_db
def test_phone_number_is_unique():
    user_model = get_user_model()
    user_model.objects.create_user(username="first", phone_number="+79991234567")

    with pytest.raises(IntegrityError), transaction.atomic():
        user_model.objects.create_user(username="second", phone_number="+79991234567")


@pytest.mark.django_db
def test_bonus_balance_cannot_be_negative():
    with pytest.raises(IntegrityError), transaction.atomic():
        get_user_model().objects.create_user(username="negative", bonus_balance=-1)


@pytest.mark.django_db
def test_profile_requires_authentication():
    assert APIClient().get("/api/profile/me/").status_code == 401


@pytest.mark.django_db
def test_profile_returns_last_ten_own_registrations(django_assert_num_queries):
    user = UserFactory(bonus_balance=Decimal("42.50"))
    other = UserFactory()
    now = timezone.now()
    registrations = []
    for index in range(12):
        event = EventFactory(title=f"Event {index}")
        registration = Registration.objects.create(user=user, event=event)
        Registration.objects.filter(pk=registration.pk).update(
            registered_at=now + timedelta(seconds=index)
        )
        registrations.append(registration)
    Registration.objects.create(user=other, event=EventFactory(title="Other"))
    client = APIClient()
    client.force_authenticate(user)
    with django_assert_num_queries(1):
        response = client.get("/api/profile/me/")
        data = response.json()
    assert response.status_code == 200
    assert data["bonus_balance"] == "42.50"
    assert [item["id"] for item in data["registrations"]] == [
        r.pk for r in reversed(registrations[-10:])
    ]
    assert data["registrations"][0]["event_title"] == "Event 11"


@pytest.mark.django_db
def test_profile_accepts_jwt_and_empty_history():
    user = UserFactory()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    response = client.get("/api/profile/me/")
    assert response.status_code == 200
    assert response.data["id"] == user.pk
    assert response.data["registrations"] == []


@pytest.mark.django_db
def test_obtain_and_refresh_jwt_for_profile():
    user = get_user_model().objects.create_user(
        username="login-user", password="test-password"
    )
    client = APIClient()
    response = client.post(
        "/api/token/",
        {"username": "login-user", "password": "test-password"},
        format="json",
    )
    assert response.status_code == 200
    refresh = response.data["refresh"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert client.get("/api/profile/me/").data["id"] == user.pk
    client.credentials()
    response = client.post("/api/token/refresh/", {"refresh": refresh}, format="json")
    assert response.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert client.get("/api/profile/me/").data["id"] == user.pk


@pytest.mark.django_db
def test_token_endpoints_reject_invalid_credentials_and_refresh():
    get_user_model().objects.create_user(
        username="login-user", password="test-password"
    )
    client = APIClient()
    assert (
        client.post(
            "/api/token/",
            {"username": "login-user", "password": "wrong"},
            format="json",
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/token/refresh/", {"refresh": "invalid"}, format="json"
        ).status_code
        == 401
    )


def test_openapi_schema_and_swagger_describe_api():
    client = APIClient()
    response = client.get("/api/schema/?format=json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assert {"get", "post"} <= paths["/api/events/"].keys()
    assert "post" in paths["/api/events/{event_id}/register/"]
    assert "post" in paths["/api/registrations/{registration_id}/cancel/"]
    assert "get" in paths["/api/profile/me/"]
    assert "post" in paths["/api/token/"]
    assert "post" in paths["/api/token/refresh/"]
    assert "201" in paths["/api/events/"]["post"]["responses"]
    assert {"400", "401", "404"} <= paths["/api/events/{event_id}/register/"]["post"][
        "responses"
    ].keys()
    assert "requestBody" in paths["/api/events/"]["post"]
    assert "requestBody" not in paths["/api/events/{event_id}/register/"]["post"]
    assert schema["components"]["securitySchemes"]["jwtAuth"]["scheme"] == "bearer"
    assert {"jwtAuth": []} in paths["/api/profile/me/"]["get"]["security"]
    assert client.get("/api/docs/").status_code == 200
