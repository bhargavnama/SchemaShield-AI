"""Trusted migration evidence and a bounded deterministic repair provider."""

import ast
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from demo.consumer.registry import OPERATION_ADAPTERS
from schemashield._local_files import InputFileError, read_registered_file
from schemashield._validation_bundle import ADAPTER_PATH, CONTRACT_V1, CONTRACT_V2
from schemashield.comparison import Change
from schemashield.contract_types import PRIMITIVE_TYPES, OperationKey, Schema
from schemashield.diagnostics import Diagnostic
from schemashield.impact import (
    Impact,
    has_unique_representation,
    inspect_response_field,
)
from schemashield.scenarios import PAYMENT_ID_RENAME, Scenario

HINT_PATH = "fixtures/m3/payment-id-rename.json"


class RepairRejected(ValueError):
    """The changes or source do not support this deterministic repair."""


@dataclass(frozen=True, slots=True)
class MigrationHint:
    scenario_id: str
    method: str
    path: str
    status: str
    media_type: str
    old_field: str
    new_field: str
    old_contract_sha256: str
    target_contract_sha256: str

    @property
    def operation(self) -> OperationKey:
        return self.method, self.path


@dataclass(frozen=True, slots=True)
class RepairContext:
    hint: MigrationHint
    hint_sha256: str
    source: bytes
    impact: Impact
    removed_change_id: str
    added_change_id: str


@dataclass(frozen=True, slots=True)
class LiteralEdit:
    line: int
    expected_original_expression: str
    replacement_expression: str


@dataclass(frozen=True, slots=True)
class Proposal:
    relative_path: str
    source_sha256: str
    old_contract_sha256: str
    target_contract_sha256: str
    edit: LiteralEdit
    candidate_sha256: str
    content: bytes


class RepairProvider(Protocol):
    def propose(self, context: RepairContext, attempt: int) -> Proposal | None: ...


def read_adapter(workspace: Path) -> bytes:
    return read_registered_file(
        workspace, ADAPTER_PATH, directory=("demo", "consumer"), suffix=".py"
    )


def read_hint_bytes(workspace: Path) -> bytes:
    return read_registered_file(
        workspace, HINT_PATH, directory=("fixtures", "m3"), suffix=".json"
    )


def read_hint(workspace: Path) -> tuple[MigrationHint, str]:
    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("duplicate hint field")
        return data

    try:
        raw = read_hint_bytes(workspace)
        # Duplicate keys must not silently change the meaning of trusted evidence.
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict) or not all(
            isinstance(value, str) for value in data.values()
        ):
            raise ValueError("expected string-valued hint fields")
        hint = MigrationHint(**data)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise RepairRejected("trusted migration hint is missing or invalid") from exc
    if (
        hint.old_field == hint.new_field
        or not all(
            re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", key)
            for key in (hint.old_field, hint.new_field)
        )
        or not all(
            re.fullmatch(r"[0-9a-f]{64}", digest)
            for digest in (hint.old_contract_sha256, hint.target_contract_sha256)
        )
    ):
        raise RepairRejected("trusted migration hint contains invalid keys or hashes")
    return hint, sha256(raw).hexdigest()


def _matches(change: Change, hint: MigrationHint, kind: str, field: str) -> bool:
    return (
        change.kind == kind
        and change.operation == hint.operation
        and change.section == "response"
        and change.status == hint.status
        and change.media_type == hint.media_type
        and change.field == (field,)
    )


def _response_schema(
    diagnostic: Diagnostic, hint: MigrationHint, *, target: bool
) -> Schema:
    contract = diagnostic.target if target else diagnostic.old
    try:
        operation = contract.operations[hint.operation]
        schema = operation.responses[hint.status].content[hint.media_type].schema
    except KeyError as exc:
        raise RepairRejected("migration representation is absent") from exc
    if schema is None or schema.type != "object" or operation.issues:
        raise RepairRejected("migration requires supported object response schemas")
    return schema


def prepare_repair(
    workspace: Path, scenario: Scenario, diagnostic: Diagnostic
) -> RepairContext:
    if (
        scenario != PAYMENT_ID_RENAME
        or scenario.old_contract.as_posix() != CONTRACT_V1
        or scenario.new_contract.as_posix() != CONTRACT_V2
    ):
        raise RepairRejected("scenario has no authorized repair fixture")
    if any(change.classification == "unknown" for change in diagnostic.changes):
        raise RepairRejected("contract comparison contains unsupported changes")
    hint, hint_hash = read_hint(workspace)
    if (
        hint.scenario_id != scenario.id
        or hint.old_contract_sha256 != diagnostic.old.sha256
        or hint.target_contract_sha256 != diagnostic.target.sha256
        or OPERATION_ADAPTERS.get(hint.operation) != ADAPTER_PATH
    ):
        raise RepairRejected(
            "trusted hint does not match the contract versions and adapter"
        )
    if len(diagnostic.changes) != 2:
        raise RepairRejected("migration requires one removal and one addition")
    removed = next(
        (
            c
            for c in diagnostic.changes
            if _matches(c, hint, "response_field_removed", hint.old_field)
        ),
        None,
    )
    added = next(
        (
            c
            for c in diagnostic.changes
            if _matches(c, hint, "response_field_added", hint.new_field)
        ),
        None,
    )
    if removed is None or added is None:
        raise RepairRejected("contract changes do not match the trusted migration hint")
    old_schema = _response_schema(diagnostic, hint, target=False)
    new_schema = _response_schema(diagnostic, hint, target=True)
    old_property = old_schema.properties.get(hint.old_field)
    new_property = new_schema.properties.get(hint.new_field)
    if (
        old_property is None
        or new_property is None
        or old_property.type not in PRIMITIVE_TYPES
        or new_property.type != old_property.type
        or hint.old_field not in old_schema.required
        or hint.new_field not in new_schema.required
    ):
        raise RepairRejected(
            "migration requires equivalent required primitive field types"
        )
    impacts = tuple(
        impact for impact in diagnostic.impacts if impact.change_id == removed.id
    )
    if (
        len(impacts) != 1
        or impacts[0].status != "observed"
        or impacts[0].reason != "literal_dictionary_subscript"
        or impacts[0].relative_path != ADAPTER_PATH
        or not has_unique_representation(
            removed, diagnostic.target.operations.get(hint.operation)
        )
    ):
        raise RepairRejected(
            "migration impact is ambiguous or outside the authorized adapter"
        )
    try:
        source = read_adapter(workspace)
        current_impacts = inspect_response_field(
            removed, ADAPTER_PATH, source, contract=diagnostic.old
        )
    except (OSError, InputFileError, SyntaxError, UnicodeError, RecursionError) as exc:
        raise RepairRejected("cannot safely verify the registered adapter") from exc
    if (
        sha256(source).hexdigest() != diagnostic.source_sha256
        or current_impacts != impacts
    ):
        raise RepairRejected("source no longer matches the diagnosed impact")
    return RepairContext(hint, hint_hash, source, impacts[0], removed.id, added.id)


def literal_replacement(context: RepairContext) -> tuple[LiteralEdit, bytes, ast.AST]:
    """Derive the only allowed bytes and their expected AST from the original."""
    try:
        text = context.source.decode("utf-8")
        if "\r" in text or text.startswith("\ufeff"):
            raise RepairRejected("repair requires UTF-8 source with LF line endings")
        tree = ast.parse(text)
    except (UnicodeError, SyntaxError, RecursionError) as exc:
        raise RepairRejected("adapter cannot be parsed for repair") from exc
    impact = context.impact
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and isinstance(node.ctx, ast.Load)
        and isinstance(node.slice, ast.Constant)
        and node.slice.value == context.hint.old_field
        and node.lineno == node.end_lineno == impact.line
        and ast.get_source_segment(text, node) == impact.expression
    ]
    if len(matches) != 1 or impact.expression is None or impact.line is None:
        raise RepairRejected("expected original expression is absent or ambiguous")
    node = matches[0]
    key = node.slice
    assert isinstance(key, ast.Constant)
    assert key.end_col_offset is not None
    lines = context.source.split(b"\n")
    line_start = sum(len(line) + 1 for line in lines[: impact.line - 1])
    start, end = line_start + key.col_offset, line_start + key.end_col_offset
    original_key = context.source[start:end]
    if original_key not in {
        quote + context.hint.old_field.encode("ascii") + quote for quote in (b"'", b'"')
    }:
        raise RepairRejected("original field key uses unsupported literal syntax")
    replacement = (
        original_key[:1] + context.hint.new_field.encode("ascii") + original_key[-1:]
    )
    expression = impact.expression.encode("utf-8")
    left, right = key.col_offset - node.col_offset, key.end_col_offset - node.col_offset
    new_expression = (expression[:left] + replacement + expression[right:]).decode(
        "utf-8"
    )
    key.value = context.hint.new_field
    return (
        LiteralEdit(impact.line, impact.expression, new_expression),
        context.source[:start] + replacement + context.source[end:],
        tree,
    )


def literal_proposal(context: RepairContext) -> Proposal:
    edit, content, _ = literal_replacement(context)
    return Proposal(
        ADAPTER_PATH,
        sha256(context.source).hexdigest(),
        context.hint.old_contract_sha256,
        context.hint.target_contract_sha256,
        edit,
        sha256(content).hexdigest(),
        content,
    )


class DeterministicRepairProvider:
    def propose(self, context: RepairContext, attempt: int) -> Proposal | None:
        if attempt != 1:
            return None
        return literal_proposal(context)
