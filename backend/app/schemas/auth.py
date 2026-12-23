"""Shared authentication and profile contracts."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

Diet = Literal["veg", "nonveg", "jain", "eggetarian"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
AllergenInput = Annotated[str, Field(min_length=1, max_length=30)]
AllergenList = Annotated[list[AllergenInput], Field(max_length=10)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def normalize_email(value: str) -> str:
    email = unicodedata.normalize("NFKC", value).strip().lower()
    if len(email) > 254 or email.count("@") != 1:
        raise ValueError("Invalid email address")
    local, domain = email.split("@")
    if (
        not 1 <= len(local) <= 64
        or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
    ):
        raise ValueError("Invalid email address")
    try:
        labels = domain.encode("idna").decode("ascii").split(".")
    except UnicodeError as exc:
        raise ValueError("Invalid email address") from exc
    if len(labels) < 2 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels
    ):
        raise ValueError("Invalid email address")
    return email


class SignupRequest(Contract):
    email: str
    password: Annotated[str, Field(min_length=10, max_length=128)]
    name: Annotated[str, Field(min_length=1, max_length=80)]

    _email = field_validator("email")(normalize_email)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginRequest(Contract):
    email: str
    password: Annotated[str, Field(min_length=1, max_length=128)]

    _email = field_validator("email")(normalize_email)


class UserView(Contract):
    id: UUID
    email: str | None
    name: str


class AuthResponse(Contract):
    user: UserView
    token: str
    expires_at: datetime


class AddressView(Contract):
    line1: str | None
    city: City | None
    lat: float | None
    lng: float | None


class ProfileView(Contract):
    city: City | None
    diet: Diet | None
    allergens: list[str]
    address: AddressView | None
    default_budget: int | None
    usual_orders: list[dict[str, str]] = Field(default_factory=list)
    diet_unset: bool


class ProfileResponse(Contract):
    profile: ProfileView
    warnings: list[str]


class MeResponse(Contract):
    user: UserView
    profile: ProfileView
    flags: dict[str, bool]


class ProfilePatch(Contract):
    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    address_text: Annotated[str, Field(max_length=300)] | None = None
    lat: float | None = None
    lng: float | None = None
    city: City | None = None
    diet: Diet | None = None
    allergens: AllergenList | None = None
    default_budget: Annotated[StrictInt, Field(ge=50, le=20000)] | None = None


class EvalRequest(Contract):
    diet: Diet
    city: City
    allergens: AllergenList = Field(default_factory=list)
    budget: Annotated[StrictInt, Field(ge=1, le=100000)] | None = None


class EvalResponse(Contract):
    token: str


class PersonalTokenRequest(Contract):
    label: Annotated[str, Field(min_length=1, max_length=80)]
    ttl_days: Annotated[StrictInt, Field(ge=1, le=30)] = 30


class PersonalTokenCreated(Contract):
    id: UUID
    token: str
    prefix: str
    expires_at: datetime


class PersonalTokenView(Contract):
    id: UUID
    prefix: str
    kind: str
    label: str | None
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    revoked: bool


class CityView(Contract):
    city: City
    restaurant_count: int
