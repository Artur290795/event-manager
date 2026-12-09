from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction


@pytest.mark.django_db
def test_user_defaults_and_optional_phone():
    user_model = get_user_model()
    first = user_model.objects.create_user(username="first", password="password")
    second = user_model.objects.create_user(username="second", password="password")

    assert first.bonus_balance == Decimal("0.00")
    assert first.phone_number is None
    assert second.phone_number is None
    assert first.check_password("password")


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
