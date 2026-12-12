"""Pydantic v2 request/response schemas with strong validation."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import OrderStatus

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class OrderItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=1000)
    unit_price_cents: int = Field(ge=0, le=100_000_000)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_email: str = Field(max_length=320)
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    items: list[OrderItemCreate] = Field(min_length=1, max_length=100)

    @field_validator("customer_email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL_RE.match(value):
            raise ValueError("invalid email address")
        return value

    @field_validator("items")
    @classmethod
    def _unique_skus(cls, items: list[OrderItemCreate]) -> list[OrderItemCreate]:
        skus = [item.sku for item in items]
        if len(skus) != len(set(skus)):
            raise ValueError("duplicate sku in items")
        return items


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sku: str
    name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_email: str
    status: OrderStatus
    currency: str
    total_cents: int
    items: list[OrderItemOut]
    created_at: datetime
    updated_at: datetime


class OrderPage(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int


class StatusTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus
