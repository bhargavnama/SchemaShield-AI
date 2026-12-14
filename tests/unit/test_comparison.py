import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from openapi_spec_validator import OpenAPIV30SpecValidator

from schemashield.comparison import compare_contracts
from schemashield.contracts import load_contract

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/m2/contract_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _write_contract(
    path: Path, paths: dict[str, Any], *, sort_keys: bool = False, version: str = "1"
) -> None:
    document = {
        "openapi": "3.0.3",
        "info": {"title": "Fixture", "version": version},
        "paths": paths,
    }
    path.write_text(json.dumps(document, sort_keys=sort_keys), encoding="utf-8")


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_labeled_semantic_changes(tmp_path: Path, case: dict[str, Any]) -> None:
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    _write_contract(old, case["old"])
    _write_contract(new, case["new"])
    for path in (old, new):
        OpenAPIV30SpecValidator(json.loads(path.read_text(encoding="utf-8"))).validate()
    changes = compare_contracts(load_contract(old), load_contract(new))

    actual = []
    for change in changes:
        summary = asdict(change)
        del summary["id"]
        del summary["evidence"]
        actual.append(
            {
                key: value
                for key, value in summary.items()
                if value is not None and value != ()
            }
        )
    assert json.loads(json.dumps(actual)) == case["expected"]


def test_ids_ignore_metadata_and_member_order(tmp_path: Path) -> None:
    case = next(case for case in CASES if case["id"] == "removed_operation")
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    _write_contract(old, case["old"])
    _write_contract(new, case["new"])
    first_old = load_contract(old)
    first = compare_contracts(first_old, load_contract(new))

    _write_contract(old, case["old"], sort_keys=True, version="changed metadata")
    _write_contract(new, case["new"], sort_keys=True, version="also changed")
    second_old = load_contract(old)
    second = compare_contracts(second_old, load_contract(new))
    assert first_old.sha256 != second_old.sha256
    assert [change.id for change in first] == [change.id for change in second]
    assert len({change.id for change in first}) == 2
    assert all(len(change.id) == 64 for change in first)


def test_unrelated_operation_is_still_compared(tmp_path: Path) -> None:
    case = next(
        item
        for item in CASES
        if item["id"] == "unsupported_composition_suppresses_comparison"
    )
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    _write_contract(
        old,
        {
            **case["old"],
            "/other": {"get": {"responses": {"204": {"description": "OK"}}}},
        },
    )
    _write_contract(new, case["new"])
    changes = compare_contracts(load_contract(old), load_contract(new))
    assert [(change.kind, change.operation) for change in changes] == [
        ("operation_removed", ("GET", "/other")),
        ("unsupported_construct", ("GET", "/payment")),
    ]


def test_removes_operation_even_when_parameter_analysis_is_unsupported(
    tmp_path: Path,
) -> None:
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    _write_contract(
        old,
        {
            "/payments/{id}": {
                "parameters": [
                    {
                        "in": "path",
                        "name": "id",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "get": {"responses": {"204": {"description": "OK"}}},
            }
        },
    )
    _write_contract(new, {})
    changes = compare_contracts(load_contract(old), load_contract(new))
    assert [(change.kind, change.classification) for change in changes] == [
        ("unsupported_construct", "unknown"),
        ("unsupported_construct", "unknown"),
        ("operation_removed", "breaking"),
    ]


def test_response_status_and_media_removals_are_independent(tmp_path: Path) -> None:
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    before = {
        "200": {
            "description": "OK",
            "content": {"application/json": {"schema": {"type": "string"}}},
        },
        "204": {"description": "No content"},
    }
    after = {"200": {"description": "OK"}, "202": {"description": "Accepted"}}
    _write_contract(old, {"/payment": {"get": {"responses": before}}})
    _write_contract(new, {"/payment": {"get": {"responses": after}}})
    changes = compare_contracts(load_contract(old), load_contract(new))
    assert [(change.kind, change.status, change.media_type) for change in changes] == [
        ("media_type_removed", "200", "application/json"),
        ("response_status_added", "202", None),
        ("response_status_removed", "204", None),
    ]


@pytest.mark.parametrize(
    ("section", "before", "after", "expected"),
    [
        ("request", "integer", "number", "compatible"),
        ("request", "number", "integer", "breaking"),
        ("response", "integer", "number", "breaking"),
        ("response", "number", "integer", "compatible"),
        ("response", "number", "number", None),
        ("request", "boolean", "boolean", None),
        ("response", "string", "integer", "breaking"),
        ("request", "integer", "boolean", "breaking"),
    ],
)
def test_primitive_value_sets(tmp_path, section, before, after, expected):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    for path, kind in ((old, before), (new, after)):
        content = {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["value"],
                    "additionalProperties": False,
                    "properties": {"value": {"type": kind}},
                }
            }
        }
        operation = {"responses": {"200": {"description": "OK"}}}
        if section == "request":
            operation["requestBody"] = {"required": True, "content": content}
        else:
            operation["responses"]["200"]["content"] = content
        _write_contract(path, {"/payment": {"post": operation}})
    actual = compare_contracts(load_contract(old), load_contract(new))
    assert [
        (change.kind, change.field, change.classification) for change in actual
    ] == (
        [] if expected is None else [("primitive_type_changed", ("value",), expected)]
    )


@pytest.mark.parametrize(
    "constraint",
    [{"enum": [1]}, {"multipleOf": 1}, {"format": "int32"}, {"nullable": True}],
)
def test_numeric_change_with_unsupported_constraint_is_unknown(tmp_path, constraint):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    for path, schema in (
        (old, {"type": "number"}),
        (new, {"type": "integer", **constraint}),
    ):
        content = {"application/json": {"schema": schema}}
        _write_contract(
            path,
            {
                "/payment": {
                    "get": {
                        "responses": {"200": {"description": "OK", "content": content}}
                    }
                }
            },
        )
    (change,) = compare_contracts(load_contract(old), load_contract(new))
    assert (change.kind, change.classification) == ("unsupported_construct", "unknown")
