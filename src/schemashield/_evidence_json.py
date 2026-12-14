"""Strict decoding for evidence used to authorize operations."""

import json
from typing import Any


def _unique_fields(items: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("duplicate evidence field")
    return fields


def _invalid_constant(_value: str) -> None:
    raise ValueError("invalid evidence JSON constant")


def load_evidence(data: str | bytes) -> Any:
    return json.loads(
        data, object_pairs_hook=_unique_fields, parse_constant=_invalid_constant
    )
