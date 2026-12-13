from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterPayload(StrictModel):
    username: str = Field(min_length=1, max_length=254, pattern=r"^[A-Za-z0-9@.+_-]+$")
    first_name: str = Field(min_length=1, max_length=150)
    last_name: str = Field(min_length=1, max_length=150)
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)
    password_confirmation: str

    @field_validator("first_name", "last_name")
    @classmethod
    def strip_required_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field is required.")
        return value

    @field_validator("email", mode="before")
    @classmethod
    def blank_email_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_password(self) -> "RegisterPayload":
        if self.password != self.password_confirmation:
            raise ValueError("Passwords do not match.")
        if self.password.isdigit():
            raise ValueError("Password cannot be entirely numeric.")
        normalized = self.password.casefold()
        if any(word in normalized for word in ("password", "qwerty", "letmein")):
            raise ValueError("Choose a less common password.")
        username = self.username.casefold()
        if len(username) > 3 and username in normalized:
            raise ValueError("Password is too similar to the User ID.")
        return self


class LoginPayload(StrictModel):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class FamilyCreatePayload(StrictModel):
    name: str = Field(min_length=1, max_length=150)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Family name is required.")
        return value


class ExpensePayload(StrictModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    category_id: int = Field(gt=0)
    expense_date: date
    subcategory_id: int | None = None
    payment_mode_id: int | None = None
    merchant_id: int | None = None

    @field_validator("amount")
    @classmethod
    def amount_has_two_places(cls, value: Decimal) -> Decimal:
        if value.as_tuple().exponent < -2:
            raise ValueError("Amount cannot have more than two decimal places.")
        return value


class LookupPayload(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    active: bool = True
    display_order: int = Field(default=0, ge=0)
    reporting_type: Literal["EXPENSE", "SAVINGS"] | None = None

    @field_validator("name")
    @classmethod
    def strip_lookup_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required.")
        return value


class ErrorResponse(StrictModel):
    detail: str


class UserSummary(StrictModel):
    id: int
    username: str
    first_name: str
    last_name: str
    is_staff: bool
    is_superuser: bool
    model_config = ConfigDict(from_attributes=True)
