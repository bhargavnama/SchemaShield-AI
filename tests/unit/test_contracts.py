import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from schemashield.contract_types import Contract
from schemashield.contracts import ContractError, load_contract

GOOD = b'{"openapi":"3.0.3","info":{"title":"Fixture","version":"1"},"paths":{}}'


def _with_components(path: Path, sections: dict[str, Any]) -> None:
    contract = json.loads(GOOD)
    contract["components"] = sections
    path.write_text(json.dumps(contract), encoding="utf-8")


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"{", "invalid JSON contract"),
        (b"\xff", "invalid JSON contract"),
        (b"[]", "expected an object"),
        (b'{"openapi":"3.0.3","openapi":"3.0.4"}', "duplicate JSON key"),
        (b'{"value":NaN}', "invalid JSON number"),
        (GOOD.replace(b"3.0.3", b"3.1.0"), "expected an OpenAPI 3.0 version"),
        (GOOD.replace(b'"version":"1"', b'"version":null'), "/info/version"),
        (GOOD.replace(b'"paths":{}', b'"paths":[]'), "/paths: expected an object"),
        (
            GOOD.replace(
                b'"paths":{}', b'"paths":{"/payment":{"get":{"responses":{}}}}'
            ),
            "operation must define a response",
        ),
        (
            GOOD.replace(
                b'"paths":{}', b'"paths":{"/payment":{"get":{"responses":{"200":{}}}}}'
            ),
            "description: expected a string",
        ),
    ],
)
def test_rejects_malformed_contract(tmp_path: Path, content: bytes, error: str) -> None:
    path = tmp_path / "contract.json"
    path.write_bytes(content)
    with pytest.raises(ContractError, match=error):
        load_contract(path)


@pytest.mark.parametrize(
    ("schema", "error"),
    [
        ({"type": []}, "invalid OpenAPI 3.0 schema type"),
        ({"type": "object", "properties": []}, "properties: expected an object"),
        ({"type": "object", "required": ["b", "b"]}, "unique field names"),
        ({"type": "object", "additionalProperties": 1}, "expected a boolean or schema"),
        ({"type": "array"}, "items: expected an object"),
        ({"type": "object", "oneOf": []}, "nonempty array of schemas"),
        ({"$ref": None}, "expected a string"),
    ],
)
def test_rejects_malformed_schema(
    tmp_path: Path, schema: dict[str, Any], error: str
) -> None:
    path = tmp_path / "contract.json"
    _with_components(path, {"schemas": {"Example": schema}})
    with pytest.raises(ContractError, match=error):
        load_contract(path)


@pytest.mark.parametrize(
    ("ref", "error"),
    [
        ("https://example.invalid/schema.json#/Payload", "external or remote"),
        ("//example.invalid/schema.json", "external or remote"),
        ("file:///tmp/other.json", "external or remote"),
        ("other.json#/Payload", "external or remote"),
        ("#/components/schemas/Unknown", "target does not exist"),
        ("#/components/schemas/S~2", "invalid JSON Pointer escape"),
        ("#/components/schemas/%xz", "invalid percent escape"),
        ("#/components/schemas/%ff", "invalid UTF-8 reference"),
    ],
)
def test_rejects_invalid_refs_in_unused_unsupported_branch(
    tmp_path: Path, ref: str, error: str
) -> None:
    path = tmp_path / "contract.json"
    _with_components(path, {"schemas": {"Unused": {"oneOf": [{"$ref": ref}]}}})
    with pytest.raises(ContractError, match=error):
        load_contract(path)


def test_limits_size_before_parsing_and_hashes_exact_bytes(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    content = GOOD.ljust(1024 * 1024, b" ")
    path.write_bytes(content)
    assert load_contract(path).sha256 == hashlib.sha256(content).hexdigest()
    path.write_bytes(content + b" ")
    with pytest.raises(ContractError, match="input exceeds 1 MiB"):
        load_contract(path)


def test_resolves_local_refs_with_uri_and_pointer_escaping(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    contract = json.loads(GOOD)
    contract["paths"] = {
        "/payment": {
            "get": {"responses": {"200": {"$ref": "#/components/responses/OK"}}}
        }
    }
    contract["components"] = {
        "responses": {
            "OK": {
                "description": "OK",
                "content": {
                    "application/json": {
                        "schema": {
                            "$ref": "#/components/schemas/Wrapper/properties/a~1b~0%20c"
                        }
                    }
                },
            }
        },
        "schemas": {
            "Wrapper": {
                "type": "object",
                "properties": {
                    "a/b~ c": {"type": "string"},
                    "$ref": {"type": "boolean"},
                },
            }
        },
    }
    path.write_text(json.dumps(contract), encoding="utf-8")
    parsed = load_contract(path)
    op = parsed.operations[("GET", "/payment")]
    schema = op.responses["200"].content["application/json"].schema
    assert schema is not None
    assert schema.type == "string"
    assert schema.pointer == "/components/schemas/Wrapper/properties/a~1b~0 c"
    assert parsed.issues == op.issues == ()


@pytest.mark.parametrize(
    "schemas",
    [
        {"A": {"$ref": "#/components/schemas/A"}},
        {
            "A": {
                "type": "object",
                "properties": {"b": {"$ref": "#/components/schemas/B"}},
            },
            "B": {"$ref": "#/components/schemas/A"},
        },
    ],
)
def test_rejects_reference_cycles(tmp_path: Path, schemas: dict[str, Any]) -> None:
    path = tmp_path / "contract.json"
    _with_components(path, {"schemas": schemas})
    with pytest.raises(ContractError, match="local reference cycle"):
        load_contract(path)


def test_rejects_excessive_reference_depth(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    schemas = {
        f"Step{i}": {"$ref": f"#/components/schemas/Step{i + 1}"} for i in range(17)
    }
    schemas["Step17"] = {"type": "string"}
    _with_components(path, {"schemas": schemas})
    with pytest.raises(ContractError, match="reference depth limit"):
        load_contract(path)


def test_rejects_excessive_document_nesting(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    path.write_bytes(b'{"x-nested":' + b"[" * 65 + b"null" + b"]" * 65 + b"}")
    with pytest.raises(ContractError, match="document nesting depth limit"):
        load_contract(path)


def test_bounds_expanded_reference_graph(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    schemas = {
        f"Step{i}": {
            "type": "object",
            "properties": {
                key: {"$ref": f"#/components/schemas/Step{i + 1}"} for key in ("a", "b")
            },
        }
        for i in range(16)
    }
    schemas["Step16"] = {"type": "string"}
    _with_components(path, {"schemas": schemas})
    with pytest.raises(ContractError, match="expanded node limit"):
        load_contract(path)


def test_registered_contract_rejects_symlinked_parent(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "contract.json").write_bytes(GOOD)
    providers = tmp_path / "demo/providers"
    providers.mkdir(parents=True)
    (providers / "contracts").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ContractError, match="could not read contract"):
        load_contract(
            Path("demo/providers/contracts/contract.json"), workspace=tmp_path
        )


def test_array_and_validation_keywords_report_unknown(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    _with_components(
        path,
        {
            "schemas": {
                "Example": {
                    "type": "array",
                    "items": {"type": "string", "format": "date"},
                }
            }
        },
    )
    issues = load_contract(path).issues
    assert {issue.pointer for issue in issues} == {
        "/components/schemas/Example/items",
        "/components/schemas/Example/items/format",
    }


@pytest.mark.parametrize(
    "example",
    [
        {"$ref": "https://example.invalid/data"},
        {"embedded": [{"$ref": "#/does/not/exist"}, {"$ref": {"arbitrary": True}}]},
    ],
)
def test_treats_literal_example_refs_as_data(tmp_path: Path, example: dict) -> None:
    from openapi_spec_validator import OpenAPIV30SpecValidator

    document = json.loads(GOOD)
    document["components"] = {
        "schemas": {"Payload": {"type": "object", "example": example}},
        "examples": {
            "Example": {"value": example},
            "Local": {"$ref": "#/components/examples/Example"},
        },
    }
    document["paths"] = {
        "/payment": {
            "get": {
                "responses": {
                    "200": {
                        "description": "OK",
                        "content": {
                            "application/json": {
                                "example": example,
                                "schema": {
                                    "$ref": "#/components/schemas/Payload",
                                },
                            },
                        },
                    },
                }
            }
        }
    }
    OpenAPIV30SpecValidator(document).validate()
    path = tmp_path / "contract.json"
    path.write_text(json.dumps(document))
    assert load_contract(path).issues == ()


@pytest.mark.parametrize("deprecated", [True, False, "true", 1, {}])
def test_validates_operation_deprecation(tmp_path: Path, deprecated: object) -> None:
    from openapi_spec_validator import OpenAPIV30SpecValidator
    from openapi_spec_validator.validation.exceptions import OpenAPIValidationError

    document = json.loads(GOOD)
    document["paths"] = {
        "/payment": {
            "get": {
                "deprecated": deprecated,
                "responses": {"200": {"description": "OK"}},
            }
        }
    }
    path = tmp_path / "contract.json"
    path.write_text(json.dumps(document))
    if isinstance(deprecated, bool):
        OpenAPIV30SpecValidator(document).validate()
        assert load_contract(path).operations[("GET", "/payment")].issues == ()
    else:
        with pytest.raises(OpenAPIValidationError):
            OpenAPIV30SpecValidator(document).validate()
        with pytest.raises(ContractError, match="/deprecated: expected a boolean"):
            load_contract(path)


@pytest.mark.parametrize(
    ("sections", "error"),
    [
        ({"examples": {"A": {"$ref": []}}}, "expected a string"),
        (
            {
                "schemas": {
                    "A": {"$ref": "#/components/schemas/B", "type": "integer"},
                    "B": {"type": "integer"},
                }
            },
            "reference has siblings",
        ),
        (
            {
                "schemas": {"A": {"$ref": "#/components/examples/A/value"}},
                "examples": {"A": {"value": {"type": "string"}}},
            },
            "expected a schema reference target",
        ),
        ({"parameters": {"A": {"$ref": "other.json"}}}, "external or remote"),
    ],
)
def test_preflights_reference_slots_even_when_unused(
    tmp_path: Path, sections: dict, error: str
) -> None:
    path = tmp_path / "contract.json"
    _with_components(path, sections)
    with pytest.raises(ContractError, match=error):
        load_contract(path)


def _metadata_contract(
    operation: dict[str, Any] | None = None, media: dict[str, Any] | None = None
) -> dict[str, Any]:
    document = json.loads(GOOD)
    document["paths"]["/payment"] = {
        "get": {
            "responses": {
                "200": {
                    "description": "OK",
                    "content": {"application/json": media if media is not None else {}},
                }
            },
            **(operation or {}),
        }
    }
    return document


def _load_metadata(path: Path, document: dict[str, Any]) -> Contract:
    path.write_text(json.dumps(document), encoding="utf-8")
    return load_contract(path)


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"tags": {"example": "wrong shape"}}, r"/tags: expected an array"),
        ({"tags": ["payments", 5]}, r"/tags/1: expected a string"),
        ({"externalDocs": []}, r"/externalDocs: expected an object"),
        ({"externalDocs": {}}, r"/externalDocs/url: expected a string"),
        ({"externalDocs": {"url": 8}}, r"/externalDocs/url: expected a string"),
        (
            {
                "externalDocs": {
                    "url": "https://example.invalid/docs",
                    "description": [],
                }
            },
            r"/externalDocs/description: expected a string",
        ),
    ],
)
def test_rejects_malformed_operation_metadata(
    tmp_path: Path, fields: dict, error: str
) -> None:
    with pytest.raises(ContractError, match=error):
        _load_metadata(tmp_path / "contract.json", _metadata_contract(fields))


@pytest.mark.parametrize(
    "site", ["root", "schema", "tag", "info", "contact", "license"]
)
def test_rejects_malformed_adjacent_metadata(tmp_path: Path, site: str) -> None:
    document = _metadata_contract()
    if site == "root":
        document["externalDocs"] = {"url": 3}
        pointer = "/externalDocs/url"
    elif site == "schema":
        document["components"] = {
            "schemas": {"Meta": {"type": "string", "externalDocs": {"url": 3}}}
        }
        pointer = "/components/schemas/Meta/externalDocs/url"
    elif site == "tag":
        document["tags"] = [{"name": "payments", "externalDocs": {"url": 3}}]
        pointer = "/tags/0/externalDocs/url"
    elif site == "info":
        document["info"]["description"] = []
        pointer = "/info/description"
    elif site == "contact":
        document["info"]["contact"] = {"email": {}}
        pointer = "/info/contact/email"
    else:
        document["info"]["license"] = {"url": "https://example.invalid/license"}
        pointer = "/info/license/name"
    with pytest.raises(ContractError, match=pointer):
        _load_metadata(tmp_path / "contract.json", document)


@pytest.mark.parametrize("location", ["inline", "local-reference"])
@pytest.mark.parametrize(
    ("example", "error"),
    [
        ({"summary": 5}, "/summary: expected a string"),
        ({"description": []}, "/description: expected a string"),
        ({"externalValue": {}}, "/externalValue: expected a string"),
        (
            {"value": None, "externalValue": "https://example.invalid/example"},
            ": value and externalValue are mutually exclusive",
        ),
    ],
)
def test_rejects_malformed_example_objects(
    tmp_path: Path, location: str, example: dict, error: str
) -> None:
    usage = (
        example if location == "inline" else {"$ref": "#/components/examples/Target"}
    )
    document = _metadata_contract(media={"examples": {"Sample": usage}})
    if location == "local-reference":
        document["components"] = {"examples": {"Target": example}}
        error = "/components/examples/Target" + error
    with pytest.raises(ContractError, match=error):
        _load_metadata(tmp_path / "contract.json", document)


def test_reports_unsupported_example_keywords(tmp_path: Path) -> None:
    document = _metadata_contract(
        media={"examples": {"A": {"unsupported": 7, "value": 1}}}
    )
    result = _load_metadata(tmp_path / "contract.json", document)
    (issue,) = result.operations[("GET", "/payment")].issues
    assert issue.pointer.endswith("/examples/A/unsupported")


def test_rejects_conflicting_media_examples(tmp_path: Path) -> None:
    document = _metadata_contract(
        media={"example": None, "examples": {"A": {"value": 1}}}
    )
    with pytest.raises(ContractError, match="mutually exclusive"):
        _load_metadata(tmp_path / "contract.json", document)


def test_valid_metadata_and_referenced_examples_preserve_nested_data(
    tmp_path: Path,
) -> None:
    from openapi_spec_validator import OpenAPIV30SpecValidator

    data = {
        "$ref": "https://example.invalid/literal-data",
        "nested": [{"summary": 7, "description": [], "externalValue": {"url": 4}}],
    }
    docs = {"url": "https://example.invalid/docs", "description": "Documentation"}
    examples = {
        "Inline": {"summary": "Example", "description": "Fixture", "value": data},
        "Alias": {"$ref": "#/components/examples/Alias"},
        "External": {"externalValue": "https://example.invalid/fixture"},
    }
    document = _metadata_contract(
        {"tags": ["payments"], "externalDocs": docs},
        {
            "schema": {"type": "object", "example": data, "externalDocs": docs},
            "examples": examples,
        },
    )
    document["tags"] = [{"name": "payments", "externalDocs": docs}]
    document["externalDocs"] = docs
    document["info"].update(
        contact={"email": "info@example.invalid"},
        license={"name": "Example", "url": "https://example.invalid/license"},
    )
    document["components"] = {
        "examples": {
            "Alias": {"$ref": "#/components/examples/Target"},
            "Target": {"value": data, "x-extension": {"$ref": "arbitrary"}},
        }
    }
    OpenAPIV30SpecValidator(document).validate()
    result = _load_metadata(tmp_path / "contract.json", document)
    assert result.issues == result.operations[("GET", "/payment")].issues == ()


@pytest.mark.parametrize("case", ["tags", "externalDocs", "example"])
def test_independent_validator_corroborates_h21_malformed_metadata(case: str) -> None:
    from openapi_spec_validator import OpenAPIV30SpecValidator
    from openapi_spec_validator.validation.exceptions import OpenAPIValidationError

    if case == "example":
        document = _metadata_contract(
            media={"examples": {"A": {"$ref": "#/components/examples/Bad"}}}
        )
        document["components"] = {
            "examples": {"Bad": {"summary": 5, "value": "arbitrary"}}
        }
    else:
        document = _metadata_contract({case: {"url": 7}})
    with pytest.raises(OpenAPIValidationError):
        OpenAPIV30SpecValidator(document).validate()
