import pytest

from backend.services.users import list_users


def test_list_users():
    assert "ada" in list_users()
    assert pytest is not None
