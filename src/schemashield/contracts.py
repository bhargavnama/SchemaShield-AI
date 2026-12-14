"""Load bounded, local OpenAPI 3.0 JSON contracts."""

import hashlib
import json
import re
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any, NoReturn, TypeAlias
from urllib.parse import unquote

from schemashield._local_files import InputFileError, read_file, read_registered_file
from schemashield.contract_types import (
    PRIMITIVE_TYPES,
    Contract,
    Issue,
    Location,
    Media,
    Operation,
    OperationKey,
    Request,
    Response,
    Schema,
    json_pointer,
)

_Object: TypeAlias = dict[str, Any]
MAX_REFERENCE_DEPTH = 16
MAX_DOCUMENT_DEPTH = 64
MAX_EXPANDED_NODES = 100_000
_METHODS = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
)
_SCHEMA_TYPES = PRIMITIVE_TYPES | {"object", "array"}
_MEDIA_TYPE = re.compile(r"[A-Za-z0-9!#$%&'+.^_`|~-]+/[A-Za-z0-9!#$%&'+.^_`|~-]+")
_VERSION = re.compile(r"3\.0\.(0|[1-9][0-9]*)")
_SURROGATE = re.compile(r"[\ud800-\udfff]")


# Structural edges from OpenAPI 3.0. Map and array contexts are marked
# separately so free-form data and user-chosen map keys never become keywords.
_CONTENT = {"content": "map:media"}
_SCHEMA_EXAMPLES = {"schema": "schema", "examples": "map:example"}
_COMPONENTS = {
    "schemas": "map:schema",
    "responses": "map:response",
    "requestBodies": "map:request body",
    "examples": "map:example",
    "parameters": "map:parameter",
    "headers": "map:header",
    "links": "map:link",
    "callbacks": "map:callback",
    "securitySchemes": "map:security scheme",
}
_CHILD_CONTEXTS = {
    "document": {"paths": "map:path item", "components": "components"},
    "components": _COMPONENTS,
    "path item": {
        **dict.fromkeys(_METHODS, "operation"),
        "parameters": "list:parameter",
    },
    "operation": {
        "parameters": "list:parameter",
        "requestBody": "request body",
        "responses": "map:response",
        "callbacks": "map:callback",
    },
    "request body": _CONTENT,
    "response": {**_CONTENT, "headers": "map:header", "links": "map:link"},
    "media": {**_SCHEMA_EXAMPLES, "encoding": "map:encoding"},
    "encoding": {"headers": "map:header"},
    "parameter": {**_CONTENT, **_SCHEMA_EXAMPLES},
    "header": {**_CONTENT, **_SCHEMA_EXAMPLES},
    "schema": {
        "properties": "map:schema",
        "additionalProperties": "schema",
        "items": "schema",
        "not": "schema",
        "allOf": "list:schema",
        "oneOf": "list:schema",
        "anyOf": "list:schema",
    },
}
_REFERENCE_CONTEXTS = frozenset(
    {"path item", *(context.removeprefix("map:") for context in _COMPONENTS.values())}
)


def _child_context(context: str, key: str, value: object) -> str:
    if context in {"map:path item", "map:response", "callback"} and key.startswith(
        "x-"
    ):
        return ""
    if context == "callback":
        return "path item"
    if context.startswith("map:"):
        return context.removeprefix("map:")
    if (
        context == "schema"
        and key == "additionalProperties"
        and not isinstance(value, dict)
    ):
        return ""
    return _CHILD_CONTEXTS.get(context, {}).get(key, "")


class ContractError(ValueError):
    """A contract is malformed, unsafe, or exceeds an input limit."""


def _invalid(at: Location, reason: str) -> NoReturn:
    raise ContractError(f"{json_pointer(at) or '<root>'}: {reason}")


def _object(value: object, at: Location) -> _Object:
    if not isinstance(value, dict):
        _invalid(at, "expected an object")
    return value


def _array(value: object, at: Location) -> list[object]:
    if not isinstance(value, list):
        _invalid(at, "expected an array")
    return value


def _text(value: object, at: Location) -> str:
    if not isinstance(value, str):
        _invalid(at, "expected a string")
    return value


def _check_optional_text(node: _Object, at: Location, *names: str) -> None:
    for name in names:
        if name in node:
            _text(node[name], (*at, name))


def _unique_object(pairs: list[tuple[str, Any]]) -> _Object:
    result: _Object = {}
    for name, value in pairs:
        if name in result:
            raise ContractError(f"duplicate JSON key {name!r}")
        result[name] = value
    return result


def _non_json_number(value: str) -> NoReturn:
    raise ContractError(f"invalid JSON number {value}")


def _reference(root: _Object, value: object, at: Location) -> tuple[_Object, Location]:
    ref = _text(value, at)
    if not ref.startswith("#"):
        _invalid(at, "external or remote references are forbidden")
    if re.search(r"%(?![\da-fA-F]{2})", ref):
        _invalid(at, "invalid percent escape in reference")
    try:
        fragment = unquote(ref[1:], errors="strict")
    except UnicodeDecodeError as exc:
        raise ContractError(f"{json_pointer(at)}: invalid UTF-8 reference") from exc
    if fragment and not fragment.startswith("/"):
        _invalid(at, "expected a local JSON Pointer reference")
    if re.search(r"~(?![01])", fragment):
        _invalid(at, "invalid JSON Pointer escape in reference")
    location = tuple(
        part.replace("~1", "/").replace("~0", "~") for part in fragment.split("/")[1:]
    )
    target: Any = root
    for part in location:
        if isinstance(target, dict) and part in target:
            target = target[part]
        elif isinstance(target, list) and re.fullmatch(r"0|[1-9][0-9]{0,6}", part):
            index = int(part)
            if index >= len(target):
                _invalid(at, "reference target does not exist")
            target = target[index]
        else:
            _invalid(at, "reference target does not exist")
    if not isinstance(target, dict):
        _invalid(at, "reference target must be an object")
    return target, location


def _check_graph(root: _Object, context: str) -> None:
    """Index structural slots, then preflight their bounded reference graph."""
    slots: dict[Location, str] = {}
    edges: dict[Location, tuple[_Object, Location]] = {}
    active: set[int] = set()
    remaining = MAX_EXPANDED_NODES
    expanding = False

    def visit(
        value: Any, at: Location, depth: int, hops: int, context: str = ""
    ) -> None:
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            _invalid(at, "document exceeds the expanded node limit")
        if hops > MAX_REFERENCE_DEPTH:
            _invalid(at, "reference depth limit exceeded")
        if depth > MAX_DOCUMENT_DEPTH:
            _invalid(at, "document nesting depth limit exceeded")
        if id(value) in active:
            _invalid(at, "local reference cycle")
        if context.startswith("map:"):
            value = _object(value, at)
        if context.startswith("list:") and not isinstance(value, list):
            _invalid(at, "expected an array")
        if context in _REFERENCE_CONTEXTS:
            value = _object(value, at)
            slots[at] = context
            if "$ref" in value:
                edges[at] = _reference(root, value["$ref"], (*at, "$ref"))
                if value.keys() - {"$ref"}:
                    _invalid(at, "reference has siblings")
        if isinstance(value, dict):
            active.add(id(value))
            if expanding and at in edges:
                target, location = edges[at]
                visit(target, location, depth + 1, hops + 1)
            for key, child in value.items():
                if _SURROGATE.search(key):
                    _invalid(at, "invalid Unicode in a JSON key")
                visit(
                    child,
                    (*at, key),
                    depth + 1,
                    hops,
                    _child_context(context, key, child),
                )
            active.remove(id(value))
        elif isinstance(value, list):
            active.add(id(value))
            item_context = (
                context.removeprefix("list:") if context.startswith("list:") else ""
            )
            for index, child in enumerate(value):
                visit(child, (*at, str(index)), depth + 1, hops, item_context)
            active.remove(id(value))
        elif isinstance(value, str) and _SURROGATE.search(value):
            _invalid(at, "invalid Unicode in a JSON string")

    # Keep indexing and expansion distinct, including when indexing plain data.
    visit(root, (), 0, 0, context)
    if not edges:
        return
    for at, (_, target) in edges.items():
        if slots.get(target) != slots[at]:
            _invalid((*at, "$ref"), f"expected a {slots[at]} reference target")
    remaining = MAX_EXPANDED_NODES
    expanding = True
    visit(root, (), 0, 0)


class _Reader:
    def __init__(self, root: _Object) -> None:
        self.root = root
        self.issues: list[Issue] = []

    def unknown(self, at: Location, reason: str) -> None:
        self.issues.append(Issue(json_pointer(at), reason))

    def keys(self, node: _Object, supported: set[str], at: Location) -> None:
        for key in sorted(node.keys() - supported):
            if not key.startswith("x-"):
                self.unknown((*at, key), "unsupported OpenAPI keyword")

    def resolve(self, value: object, at: Location) -> tuple[_Object, Location]:
        node = _object(value, at)
        # The graph preflight has already checked cycles, depth, and expansion.
        while "$ref" in node:
            node, at = _reference(self.root, node["$ref"], (*at, "$ref"))
        return node, at

    def external_docs(self, node: _Object, at: Location) -> None:
        if "externalDocs" in node:
            here = (*at, "externalDocs")
            docs = _object(node["externalDocs"], here)
            self.keys(docs, {"url", "description"}, here)
            _text(docs.get("url"), (*here, "url"))
            _check_optional_text(docs, here, "description")

    def info(self, value: object) -> str:
        at = ("info",)
        node = _object(value, at)
        self.keys(
            node,
            {"title", "version", "description", "termsOfService", "contact", "license"},
            at,
        )
        _text(node.get("title"), (*at, "title"))
        _check_optional_text(node, at, "description", "termsOfService")
        if "contact" in node:
            here = (*at, "contact")
            contact = _object(node["contact"], here)
            self.keys(contact, {"name", "url", "email"}, here)
            _check_optional_text(contact, here, "name", "url", "email")
        if "license" in node:
            here = (*at, "license")
            license_info = _object(node["license"], here)
            self.keys(license_info, {"name", "url"}, here)
            _text(license_info.get("name"), (*here, "name"))
            _check_optional_text(license_info, here, "url")
        return _text(node.get("version"), (*at, "version"))

    def tag(self, value: object, at: Location) -> None:
        node = _object(value, at)
        self.keys(node, {"name", "description", "externalDocs"}, at)
        _text(node.get("name"), (*at, "name"))
        _check_optional_text(node, at, "description")
        self.external_docs(node, at)

    def example(self, value: object, at: Location) -> None:
        node, at = self.resolve(value, at)
        self.keys(node, {"summary", "description", "value", "externalValue"}, at)
        _check_optional_text(node, at, "summary", "description", "externalValue")
        if "value" in node and "externalValue" in node:
            _invalid(at, "value and externalValue are mutually exclusive")

    def schema(self, value: object, at: Location) -> Schema:
        node, at = self.resolve(value, at)
        self.keys(
            node,
            {
                "type",
                "properties",
                "required",
                "additionalProperties",
                "title",
                "description",
                "example",
                "externalDocs",
                "deprecated",
            },
            at,
        )
        kind = node.get("type")
        if "type" not in node:
            self.unknown(at, "schema has no explicit type")
        elif not isinstance(kind, str) or kind not in _SCHEMA_TYPES:
            _invalid((*at, "type"), "invalid OpenAPI 3.0 schema type")
        _check_optional_text(node, at, "title", "description", "format")
        self.external_docs(node, at)
        for keyword in ("nullable", "readOnly", "writeOnly", "deprecated"):
            if keyword in node and not isinstance(node[keyword], bool):
                _invalid((*at, keyword), "expected a boolean")

        raw_properties = _object(node.get("properties", {}), (*at, "properties"))
        required = node.get("required", [])
        if (
            not isinstance(required, list)
            or any(not isinstance(name, str) for name in required)
            or len(set(required)) != len(required)
        ):
            _invalid((*at, "required"), "expected an array of unique field names")
        if set(required) - raw_properties.keys():
            self.unknown(
                (*at, "required"), "required field lacks an explicit property schema"
            )
        extra = node.get("additionalProperties", True)
        if isinstance(extra, dict):
            self.unknown(
                (*at, "additionalProperties"), "schema-valued additional properties"
            )
            self.schema(extra, (*at, "additionalProperties"))
        elif not isinstance(extra, bool):
            _invalid(
                (*at, "additionalProperties"), "expected a boolean or schema object"
            )
        if kind != "object" and node.keys() & {
            "properties",
            "required",
            "additionalProperties",
        }:
            self.unknown(at, "object keywords on a schema without object type")
        if kind == "array" or "items" in node:
            self.schema(node.get("items"), (*at, "items"))
        for keyword in ("allOf", "anyOf", "oneOf"):
            if keyword in node:
                variants = node[keyword]
                if not isinstance(variants, list) or not variants:
                    _invalid((*at, keyword), "expected a nonempty array of schemas")
                for index, variant in enumerate(variants):
                    self.schema(variant, (*at, keyword, str(index)))
        if "not" in node:
            self.schema(node["not"], (*at, "not"))
        properties = {
            name: self.schema(child, (*at, "properties", name))
            for name, child in raw_properties.items()
        }
        return Schema(
            json_pointer(at), kind, properties, frozenset(required), extra is not False
        )

    def content(self, value: object, at: Location) -> dict[str, Media]:
        result: dict[str, Media] = {}
        for name, raw in _object(value, at).items():
            here = (*at, name)
            if not _MEDIA_TYPE.fullmatch(name):
                self.unknown(
                    here, "media type is not a concrete type/subtype without parameters"
                )
            key = name.lower()
            if key in result:
                _invalid(here, "duplicate media type")
            node = _object(raw, here)
            self.keys(node, {"schema", "example", "examples"}, here)
            if "examples" in node:
                if "example" in node:
                    _invalid(here, "example and examples are mutually exclusive")
                examples_at = (*here, "examples")
                for example_name, example in _object(
                    node["examples"], examples_at
                ).items():
                    self.example(example, (*examples_at, example_name))
            schema = (
                self.schema(node["schema"], (*here, "schema"))
                if "schema" in node
                else None
            )
            result[key] = Media(json_pointer(here), schema)
        return result

    def request(self, value: object, at: Location) -> Request:
        node, at = self.resolve(value, at)
        self.keys(node, {"description", "content", "required"}, at)
        _check_optional_text(node, at, "description")
        required = node.get("required", False)
        if not isinstance(required, bool):
            _invalid((*at, "required"), "expected a boolean")
        content = self.content(node.get("content"), (*at, "content"))
        if not content:
            _invalid((*at, "content"), "request body must define content")
        return Request(json_pointer(at), required, content)

    def response(self, value: object, at: Location) -> Response:
        node, at = self.resolve(value, at)
        self.keys(node, {"description", "content"}, at)
        _text(node.get("description"), (*at, "description"))
        return Response(
            json_pointer(at), self.content(node.get("content", {}), (*at, "content"))
        )

    def operation(
        self, value: object, at: Location, path_issues: list[Issue]
    ) -> Operation:
        node = _object(value, at)
        _check_optional_text(node, at, "summary", "description", "operationId")
        self.external_docs(node, at)
        if "tags" in node:
            tags_at = (*at, "tags")
            for index, tag in enumerate(_array(node["tags"], tags_at)):
                _text(tag, (*tags_at, str(index)))
        if "deprecated" in node and not isinstance(node["deprecated"], bool):
            _invalid((*at, "deprecated"), "expected a boolean")
        self.keys(
            node,
            {
                "tags",
                "summary",
                "description",
                "externalDocs",
                "operationId",
                "requestBody",
                "responses",
                "deprecated",
            },
            at,
        )
        responses: dict[str, Response] = {}
        for status, response in _object(
            node.get("responses"), (*at, "responses")
        ).items():
            here = (*at, "responses", status)
            if status.startswith("x-"):
                continue
            if re.fullmatch(r"[1-5][0-9]{2}", status) is None:
                if status != "default" and re.fullmatch(r"[1-5]XX", status) is None:
                    _invalid(here, "invalid HTTP response status")
                self.unknown(here, "fallback or range response status")
            responses[status] = self.response(response, here)
        if not responses:
            _invalid((*at, "responses"), "operation must define a response")
        request = (
            self.request(node["requestBody"], (*at, "requestBody"))
            if "requestBody" in node
            else None
        )
        return Operation(
            json_pointer(at), responses, request, tuple(path_issues + self.issues)
        )


def _normalize(root: _Object, digest: str) -> Contract:
    version = _text(root.get("openapi"), ("openapi",))
    if _VERSION.fullmatch(version) is None:
        _invalid(("openapi",), "expected an OpenAPI 3.0 version")
    document = _Reader(root)
    document.keys(
        root, {"openapi", "info", "paths", "components", "tags", "externalDocs"}, ()
    )
    api_version = document.info(root.get("info"))
    document.external_docs(root, ())
    if "tags" in root:
        for index, tag in enumerate(_array(root["tags"], ("tags",))):
            document.tag(tag, ("tags", str(index)))

    operations: dict[OperationKey, Operation] = {}
    for path, item in _object(root.get("paths"), ("paths",)).items():
        if path.startswith("x-"):
            continue
        at = ("paths", path)
        if not path.startswith("/"):
            _invalid(at, "operation path must start with '/'")
        reader = _Reader(root)
        node, at = reader.resolve(item, at)
        reader.keys(node, set(_METHODS) | {"summary", "description"}, at)
        _check_optional_text(node, at, "summary", "description")
        if "{" in path or "}" in path:
            reader.unknown(
                ("paths", path), "templated paths require parameter analysis"
            )
        if not node.keys() & _METHODS:
            document.issues.extend(reader.issues)
        for method in sorted(node.keys() & _METHODS):
            operations[(method.upper(), path)] = _Reader(root).operation(
                node[method], (*at, method), reader.issues
            )

    components = _object(root.get("components", {}), ("components",))
    document.keys(
        components,
        {"schemas", "requestBodies", "responses", "examples"},
        ("components",),
    )
    component_reader = _Reader(root)
    for section, read in (
        ("schemas", component_reader.schema),
        ("requestBodies", component_reader.request),
        ("responses", component_reader.response),
        ("examples", component_reader.example),
    ):
        at = ("components", section)
        for name, value in _object(components.get(section, {}), at).items():
            if re.fullmatch(r"[A-Za-z0-9._-]+", name) is None:
                _invalid((*at, name), "invalid component name")
            read(value, (*at, name))
    local = {issue for operation in operations.values() for issue in operation.issues}
    document.issues.extend(
        issue for issue in component_reader.issues if issue not in local
    )
    return Contract(digest, version, api_version, operations, tuple(document.issues))


def load_contract(path: Path, *, workspace: Path | None = None) -> Contract:
    """Read, hash, validate, and normalize a local JSON file."""
    try:
        raw = (
            read_file(path)
            if workspace is None
            else read_registered_file(
                workspace,
                path.as_posix(),
                directory=("demo", "providers", "contracts"),
                suffix=".json",
            )
        )
    except (OSError, InputFileError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else str(exc)
        raise ContractError(f"could not read contract {path.name}: {reason}") from exc
    try:
        decoded = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_non_json_number,
            parse_float=Decimal,
        )
    except ContractError:
        raise
    except (ValueError, RecursionError, DecimalException) as exc:
        raise ContractError(f"invalid JSON contract: {exc}") from exc
    root = _object(decoded, ())
    version = root.get("openapi")
    supported = isinstance(version, str) and _VERSION.fullmatch(version) is not None
    _check_graph(root, "document" if supported else "")
    return _normalize(root, hashlib.sha256(raw).hexdigest())
