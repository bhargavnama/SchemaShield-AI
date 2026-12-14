"""Normalized OpenAPI values shared by the loader and comparator."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TypeAlias

OperationKey: TypeAlias = tuple[str, str]
Location: TypeAlias = tuple[str, ...]
PRIMITIVE_TYPES = frozenset({"string", "integer", "number", "boolean"})


def json_pointer(location: Location) -> str:
    return "".join(
        "/" + part.replace("~", "~0").replace("/", "~1") for part in location
    )


@dataclass(frozen=True, slots=True)
class Issue:
    pointer: str
    reason: str


@dataclass(frozen=True, slots=True)
class Schema:
    pointer: str
    type: str | None
    properties: Mapping[str, "Schema"] = field(default_factory=dict)
    required: frozenset[str] = frozenset()
    allows_extra: bool = True


@dataclass(frozen=True, slots=True)
class Media:
    pointer: str
    schema: Schema | None


@dataclass(frozen=True, slots=True)
class Response:
    pointer: str
    content: Mapping[str, Media]


@dataclass(frozen=True, slots=True)
class Request:
    pointer: str
    required: bool
    content: Mapping[str, Media]


@dataclass(frozen=True, slots=True)
class Operation:
    pointer: str
    responses: Mapping[str, Response]
    request: Request | None
    issues: tuple[Issue, ...]


@dataclass(frozen=True, slots=True)
class Contract:
    sha256: str
    openapi_version: str
    api_version: str
    operations: Mapping[OperationKey, Operation]
    issues: tuple[Issue, ...]
