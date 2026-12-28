"""Shared attribute declarations for the platform adapters' coverage."""

from __future__ import annotations

from olheidor.usecase.observation import model

PRICE = model.AttributeDefinition(code="price", label="Price", value_type=model.ValueType.MONEY, unit="BRL")
LIST_PRICE = model.AttributeDefinition(
    code="list_price",
    label="List price",
    value_type=model.ValueType.MONEY,
    unit="BRL",
)
CATEGORY = model.AttributeDefinition(code="category", label="Category", value_type=model.ValueType.ENUM)
