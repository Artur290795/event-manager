"""Общие фикстуры тестов приложения мероприятий."""

import pytest

from .factories import EventFactory


@pytest.fixture
def event(db):
    return EventFactory()
