from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models import Expense
from app.schemas import ExpensePayload, RegisterPayload


def test_registration_accepts_email_shaped_user_id_and_optional_contact_email():
    payload = RegisterPayload(
        username="person@example.com",
        first_name="First",
        last_name="Last",
        email="",
        password="Strong-pass-123",
        password_confirmation="Strong-pass-123",
    )

    assert payload.username == "person@example.com"
    assert payload.email is None


@pytest.mark.parametrize(
    "values",
    [
        {"username": "not valid", "password": "Strong-pass-123", "password_confirmation": "Strong-pass-123"},
        {"username": "user", "password": "Strong-pass-123", "password_confirmation": "Different-pass-123"},
        {"username": "user", "password": "123456789", "password_confirmation": "123456789"},
    ],
)
def test_registration_rejects_invalid_id_or_weak_confirmation(values):
    with pytest.raises(ValidationError):
        RegisterPayload(first_name="First", last_name="Last", **values)


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-1"), Decimal("1.001")])
def test_expense_requires_positive_amount_with_two_decimal_places(amount):
    with pytest.raises(ValidationError):
        ExpensePayload(amount=amount, category_id=1, expense_date="2026-01-01")


def test_expense_payload_rejects_client_supplied_owner_or_family():
    with pytest.raises(ValidationError):
        ExpensePayload(
            amount="10.00",
            category_id=1,
            expense_date="2026-01-01",
            owner_id=99,
            family_id=99,
        )


def test_public_registration_rejects_admin_flags():
    with pytest.raises(ValidationError):
        RegisterPayload(
            username="new-user",
            first_name="New",
            last_name="User",
            password="Strong-pass-123",
            password_confirmation="Strong-pass-123",
            is_staff=True,
        )


def test_merchant_maps_to_existing_order_category_column():
    assert "order_category_id" in Expense.__table__.c
    foreign_key = next(iter(Expense.__table__.c.order_category_id.foreign_keys))
    assert foreign_key.target_fullname == "expenses_ordercategory.id"
