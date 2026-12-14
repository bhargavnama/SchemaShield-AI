"""Compare normalized contracts by operation, representation, and field."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Literal, TypeAlias

from schemashield.contract_types import (
    PRIMITIVE_TYPES,
    Contract,
    Issue,
    Media,
    Operation,
    OperationKey,
    Request,
    Schema,
)

Classification: TypeAlias = Literal[
    "breaking", "potentially_breaking", "compatible", "unknown"
]
Section: TypeAlias = Literal["request", "response"]
Evidence: TypeAlias = dict[str, str | bool]


@dataclass(frozen=True, slots=True)
class Change:
    id: str
    kind: str
    classification: Classification
    operation: OperationKey | None
    old_pointer: str | None
    new_pointer: str | None
    section: Section | None
    status: str | None
    media_type: str | None
    field: tuple[str, ...]
    evidence: Evidence


@dataclass(frozen=True, slots=True)
class _Scope:
    operation: OperationKey | None
    section: Section | None = None
    status: str | None = None
    media_type: str | None = None
    field: tuple[str, ...] = ()


class _Comparison:
    def __init__(self) -> None:
        self.changes: list[Change] = []

    def record(
        self,
        scope: _Scope,
        kind: str,
        classification: Classification,
        old: str | None,
        new: str | None,
        **evidence: str | bool,
    ) -> None:
        identity = [
            kind,
            scope.operation,
            scope.section,
            scope.status,
            scope.media_type,
            scope.field,
            evidence,
        ]
        if kind == "unsupported_construct":
            identity.extend([old, new])
        change_id = hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        self.changes.append(
            Change(
                change_id,
                kind,
                classification,
                scope.operation,
                old,
                new,
                scope.section,
                scope.status,
                scope.media_type,
                scope.field,
                evidence,
            )
        )

    def unsupported(
        self, scope: _Scope, old: tuple[Issue, ...], new: tuple[Issue, ...]
    ) -> None:
        before, after = set(old), set(new)
        for issue in sorted(
            before | after, key=lambda item: (item.pointer, item.reason)
        ):
            self.record(
                scope,
                "unsupported_construct",
                "unknown",
                issue.pointer if issue in before else None,
                issue.pointer if issue in after else None,
                reason=issue.reason,
            )

    def operation(self, scope: _Scope, old: Operation, new: Operation) -> None:
        self.request(replace(scope, section="request"), old.request, new.request)
        for status in sorted(old.responses.keys() | new.responses.keys()):
            response_scope = replace(scope, section="response", status=status)
            previous, current = old.responses.get(status), new.responses.get(status)
            if previous is None:
                assert current is not None
                self.record(
                    response_scope,
                    "response_status_added",
                    "potentially_breaking",
                    None,
                    current.pointer,
                )
            elif current is None:
                self.record(
                    response_scope,
                    "response_status_removed",
                    "breaking",
                    previous.pointer,
                    None,
                )
            else:
                self.content(response_scope, previous.content, current.content)

    def request(self, scope: _Scope, old: Request | None, new: Request | None) -> None:
        if new is None:
            if old is not None:
                self.record(
                    scope,
                    "request_body_removed",
                    "potentially_breaking",
                    old.pointer,
                    None,
                )
            return
        if old is None:
            self.record(
                scope,
                "request_body_added",
                "breaking" if new.required else "compatible",
                None,
                new.pointer,
                required=new.required,
            )
            return
        if old.required != new.required:
            self.record(
                scope,
                "request_body_requirement_changed",
                "breaking" if new.required else "compatible",
                old.pointer,
                new.pointer,
                old_required=old.required,
                new_required=new.required,
            )
        self.content(scope, old.content, new.content)

    def content(
        self, scope: _Scope, old: Mapping[str, Media], new: Mapping[str, Media]
    ) -> None:
        for media_type in sorted(old.keys() | new.keys()):
            media_scope = replace(scope, media_type=media_type)
            prev, cur = old.get(media_type), new.get(media_type)
            if prev is None:
                assert cur is not None
                self.record(
                    media_scope,
                    "media_type_added",
                    "compatible"
                    if scope.section == "request"
                    else "potentially_breaking",
                    None,
                    cur.pointer,
                )
            elif cur is None:
                self.record(
                    media_scope, "media_type_removed", "breaking", prev.pointer, None
                )
            elif prev.schema is not None and cur.schema is not None:
                self.schema(media_scope, prev.schema, cur.schema)
            elif prev.schema is not None or cur.schema is not None:
                self.record(
                    media_scope,
                    "schema_presence_changed",
                    "unknown",
                    prev.pointer,
                    cur.pointer,
                    old_has_schema=prev.schema is not None,
                    new_has_schema=cur.schema is not None,
                )

    def schema(self, scope: _Scope, old: Schema, new: Schema) -> None:
        if old.type != new.type:
            primitives = old.type in PRIMITIVE_TYPES and new.type in PRIMITIVE_TYPES
            classification: Classification = "unknown"
            if primitives:
                # Clients keep sending old requests and consuming old response types.
                accepted, produced = (
                    (new.type, old.type)
                    if scope.section == "request"
                    else (old.type, new.type)
                )
                classification = (
                    "compatible"
                    if (accepted, produced) == ("number", "integer")
                    else "breaking"
                )
            self.record(
                scope,
                "primitive_type_changed" if primitives else "schema_shape_changed",
                classification,
                old.pointer + "/type",
                new.pointer + "/type",
                old_type=old.type or "unspecified",
                new_type=new.type or "unspecified",
            )
        elif old.type == "object":
            if old.allows_extra != new.allows_extra:
                self.record(
                    scope,
                    "additional_properties_changed",
                    "unknown",
                    old.pointer,
                    new.pointer,
                    old_allows_extra=old.allows_extra,
                    new_allows_extra=new.allows_extra,
                )
            for name in sorted(old.properties.keys() | new.properties.keys()):
                self.field(replace(scope, field=(*scope.field, name)), name, old, new)

    def field(self, scope: _Scope, name: str, old: Schema, new: Schema) -> None:
        before, after = old.properties.get(name), new.properties.get(name)
        old_required, new_required = name in old.required, name in new.required
        if after is None:
            assert before is not None
            self.record(
                scope,
                f"{scope.section}_field_removed",
                "breaking"
                if scope.section == "response" and old_required
                else "potentially_breaking",
                before.pointer,
                None,
                old_required=old_required,
            )
            return
        if scope.section == "request" and new_required and not old_required:
            self.record(
                scope,
                "required_request_field_added",
                "breaking",
                before.pointer if before else None,
                after.pointer,
                previously_declared=before is not None,
            )
        elif before is None:
            classification: Classification
            if scope.section == "response":
                classification = (
                    "compatible" if old.allows_extra else "potentially_breaking"
                )
            else:
                classification = (
                    "potentially_breaking" if old.allows_extra else "compatible"
                )
            self.record(
                scope,
                f"{scope.section}_field_added",
                classification,
                None,
                after.pointer,
                new_required=new_required,
                old_allows_extra=old.allows_extra,
            )
        elif old_required != new_required:
            classification = "compatible"
            if scope.section == "response" and old_required:
                classification = "breaking"
            self.record(
                scope,
                f"{scope.section}_field_requirement_changed",
                classification,
                before.pointer,
                after.pointer,
                old_required=old_required,
                new_required=new_required,
            )
        if before is not None:
            self.schema(scope, before, after)


def compare_contracts(old: Contract, new: Contract) -> tuple[Change, ...]:
    comparison = _Comparison()
    comparison.unsupported(_Scope(None), old.issues, new.issues)
    for key in sorted(old.operations.keys() | new.operations.keys()):
        scope = _Scope(key)
        before, after = old.operations.get(key), new.operations.get(key)
        old_issues, new_issues = (
            before.issues if before else (),
            after.issues if after else (),
        )
        comparison.unsupported(scope, old_issues, new_issues)
        if after is None:
            assert before is not None
            comparison.record(
                scope, "operation_removed", "breaking", before.pointer, None
            )
            continue
        if old.issues or new.issues or old_issues or new_issues:
            continue
        if before is None:
            comparison.record(
                scope, "operation_added", "compatible", None, after.pointer
            )
        else:
            comparison.operation(scope, before, after)
    return tuple(comparison.changes)
