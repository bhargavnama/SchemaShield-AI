import json
import os
from dataclasses import replace
from pathlib import Path
from textwrap import dedent, indent

import pytest

from schemashield.comparison import Change, compare_contracts
from schemashield.contracts import load_contract
from schemashield.impact import analyze_impacts

OPERATION = ("GET", "/payment")
ADAPTER = "demo/consumer/adapter.py"


@pytest.fixture
def changes(tmp_path: Path) -> tuple[Change, ...]:
    results = []
    for version, fields in (
        ("old", {"legacy_id": {"type": "string"}}),
        ("new", {}),
    ):
        content = {
            "application/json": {"schema": {"type": "object", "properties": fields}}
        }
        contract = {
            "openapi": "3.0.3",
            "info": {"title": "Fixture", "version": version},
            "paths": {
                "/payment": {
                    "get": {
                        "responses": {"200": {"description": "OK", "content": content}}
                    }
                }
            },
        }
        path = tmp_path / f"{version}.json"
        path.write_text(json.dumps(contract), encoding="utf-8")
        results.append(load_contract(path))
    return compare_contracts(*results)


def _analyze(changes, workspace, registry):
    return analyze_impacts(
        changes, workspace, registry, contract=load_contract(workspace / "old.json")
    )


def _write_adapter(workspace: Path, text: str) -> Path:
    path = workspace / ADAPTER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip("\n"), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("expression", "status", "reason"),
    [
        ('payload["legacy_id"]', "observed", "literal_dictionary_subscript"),
        ('payload.get("legacy_id")', "observed", "literal_dictionary_get"),
        ("payload[key]", "unknown", "dynamic_dictionary_key"),
        ("payload.get(key)", "unknown", "dynamic_dictionary_key"),
        ('unrelated["legacy_id"]', "unknown", "unverified_response_origin"),
    ],
)
def test_labeled_ast_evidence(
    tmp_path: Path,
    changes: tuple[Change, ...],
    expression: str,
    status: str,
    reason: str,
) -> None:
    _write_adapter(
        tmp_path,
        f"""
        def fetch(client, key, unrelated):
            response = client.get("/payment")
            payload = response.json()
            return "é", {expression}
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason) == (status, reason)
    assert (impact.relative_path, impact.line, impact.expression) == (
        ADAPTER,
        4,
        expression,
    )


@pytest.mark.parametrize(
    ("path_argument", "setup"),
    [
        ('"/another"', ""),
        ('"/payment"', "    payload = other\n"),
        ("ENDPOINT", '    ENDPOINT = "/another"\n'),
        ('"/payment"', "    if other:\n        other()\n"),
    ],
)
def test_ambiguous_origin_remains_unknown(
    tmp_path: Path, changes: tuple[Change, ...], path_argument: str, setup: str
) -> None:
    _write_adapter(
        tmp_path,
        'ENDPOINT = "/payment"\n'
        "def fetch(client, other):\n"
        f"    response = client.get({path_argument})\n"
        "    payload = response.json()\n"
        f'{setup}    return payload["legacy_id"]\n',
    )
    impacts = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert all(impact.status == "unknown" for impact in impacts)
    assert any(impact.expression == 'payload["legacy_id"]' for impact in impacts)


def test_ast_parse_does_not_execute_adapter(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(
        tmp_path,
        """
        raise RuntimeError("adapter execution is outside analysis scope")
        def fetch(client):
            response = client.get("/payment")
            payload = response.json()
            return payload["legacy_id"]
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.line) == ("observed", 5)


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/source.py",
        "../source.py",
        "demo/consumer/../../source.py",
        "demo/other/source.py",
        "demo/consumer/source.json",
        "demo/consumer//source.py",
        "demo/consumer/C:\\source.py",
    ],
)
def test_rejects_unauthorized_adapter_paths(
    tmp_path: Path, changes: tuple[Change, ...], path: str
) -> None:
    (impact,) = _analyze(changes, tmp_path, {OPERATION: path})
    assert (impact.status, impact.reason, impact.relative_path) == (
        "unknown",
        "adapter_unavailable",
        None,
    )
    assert impact.evidence == "unsafe registered file path"


@pytest.mark.parametrize("link", ["file", "directory", "hardlink"])
def test_rejects_linked_adapters(
    tmp_path: Path, changes: tuple[Change, ...], link: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "adapter.py"
    target.write_text('value = "outside the consumer directory"\n', encoding="utf-8")
    consumer = tmp_path / "demo/consumer"
    consumer.parent.mkdir()
    if link == "directory":
        consumer.symlink_to(outside, target_is_directory=True)
    else:
        consumer.mkdir()
        if link == "file":
            (consumer / target.name).symlink_to(target)
        else:
            os.link(target, consumer / target.name)
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.relative_path) == (
        "unknown",
        "adapter_unavailable",
        None,
    )


def test_unregistered_operation_requires_review(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(tmp_path, 'raise RuntimeError("unregistered")')
    (impact,) = _analyze(changes, tmp_path, {})
    assert (impact.status, impact.reason) == ("unknown", "unregistered_operation")


def test_invalid_source_requires_review(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(tmp_path, "def invalid(")
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason) == ("unknown", "adapter_unavailable")


def test_nested_literal_read_is_matched_by_full_path(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(
        tmp_path,
        """
        def fetch(client):
            response = client.get("/payment")
            payload = response.json()
            return payload["detail"]["legacy_id"], payload["other"]["legacy_id"]
        """,
    )
    nested = replace(changes[0], field=("detail", "legacy_id"))
    (impact,) = _analyze((nested,), tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.expression) == (
        "observed",
        'payload["detail"]["legacy_id"]',
    )


@pytest.mark.parametrize("variant", [{"status": "404"}, {"media_type": "text/xml"}])
def test_other_response_representations_require_review(
    tmp_path: Path, changes: tuple[Change, ...], variant: dict[str, str]
) -> None:
    change = replace(changes[0], **variant)
    (impact,) = _analyze((change,), tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason) == ("unknown", "unsupported_impact_kind")


@pytest.mark.parametrize(
    "setup",
    [
        'payload["legacy_id"] = "local"',
        'alias = payload\n    alias["legacy_id"] = "local"',
        'payload.update(legacy_id="local")',
        'payload.pop("legacy_id")',
        "mutate(payload)",
        "mutate()",
        'if client:\n        payload["legacy_id"] = "local"',
    ],
)
def test_possible_payload_mutation_downgrades_literal_read(tmp_path, changes, setup):
    _write_adapter(
        tmp_path,
        "def fetch(client):\n"
        '    response = client.get("/payment")\n'
        "    payload = response.json()\n"
        f"    {setup}\n"
        '    return payload["legacy_id"]\n',
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        "unknown",
        "unresolved_reachability",
        'payload["legacy_id"]',
    )


@pytest.mark.parametrize(
    ("statements", "status", "reason", "expression"),
    [
        ('note: payload["legacy_id"] = None', "unknown", "no_literal_match", None),
        (
            'note: str = payload["legacy_id"]',
            "observed",
            "literal_dictionary_subscript",
            'payload["legacy_id"]',
        ),
        (
            'sink[payload["legacy_id"]]: int',
            "unknown",
            "unverified_response_origin",
            'payload["legacy_id"]',
        ),
        (
            'sink[payload["legacy_id"]]: int = 7',
            "unknown",
            "unverified_response_origin",
            'payload["legacy_id"]',
        ),
        ('return False and payload["legacy_id"]', "unknown", "no_literal_match", None),
        ('return True or payload["legacy_id"]', "unknown", "no_literal_match", None),
    ],
)
def test_executable_parts_of_function_statements(
    tmp_path: Path,
    changes: tuple[Change, ...],
    statements: str,
    status: str,
    reason: str,
    expression: str | None,
) -> None:
    _write_adapter(
        tmp_path,
        f"""
        def fetch(client, sink):
            response = client.get("/payment")
            payload = response.json()
            {statements}
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        status,
        reason,
        expression,
    )


@pytest.mark.parametrize(
    ("before_fetch", "reasons"),
    [
        pytest.param("    return None\n", ("no_literal_match",), id="return"),
        pytest.param(
            '    raise ValueError("stop")\n', ("no_literal_match",), id="raise"
        ),
        pytest.param(
            "    if condition:\n        return None\n",
            ("literal_dictionary_subscript",),
            id="conditional-return",
        ),
        pytest.param(
            "    if condition is None:\n        return None\n    extra = 1\n",
            ("literal_dictionary_subscript",),
            id="parameter-identity-test-with-follow-on-assignment",
        ),
        pytest.param(
            "    local_condition = True\n"
            "    if local_condition:\n        return None\n",
            ("unresolved_reachability",),
            id="local-condition-outside-supported-grammar",
        ),
        pytest.param(
            "    if True:\n        return None\n",
            ("no_literal_match",),
            id="literal-condition-exit",
        ),
        pytest.param(
            "    if condition:\n        return None\n"
            "    else:\n        raise ValueError\n",
            ("no_literal_match",),
            id="both-branches-exit",
        ),
        pytest.param(
            "    try:\n        pass\n    finally:\n        return None\n",
            ("no_literal_match",),
            id="finally-exit",
        ),
        pytest.param(
            "    try:\n        return None\n    finally:\n        pass\n",
            ("unresolved_reachability",),
            id="try-return-finally-pass",
        ),
        pytest.param(
            "    try:\n        raise ValueError\n    finally:\n        pass\n",
            ("unresolved_reachability",),
            id="try-raise-finally-pass",
        ),
        pytest.param(
            "    try:\n        raise ValueError\n"
            "    except ValueError:\n        pass\n",
            ("unresolved_reachability",),
            id="exception-handler-can-continue",
        ),
        pytest.param(
            "    def helper():\n        return None\n",
            ("literal_dictionary_subscript",),
            id="nested-function",
        ),
        pytest.param(
            "    while True:\n        continue\n",
            ("unresolved_reachability",),
            id="literal-infinite-continue",
        ),
        pytest.param(
            "    while True:\n        pass\n",
            ("unresolved_reachability",),
            id="literal-infinite-pass",
        ),
        pytest.param(
            "    while True:\n        def helper():\n            return None\n",
            ("unresolved_reachability",),
            id="literal-infinite-nested-function-return",
        ),
        pytest.param(
            "    while True:\n        for item in items:\n            break\n",
            ("unresolved_reachability",),
            id="literal-infinite-nested-loop-break",
        ),
        pytest.param(
            "    while True:\n        if condition:\n            break\n",
            ("unresolved_reachability",),
            id="loop-may-break",
        ),
        pytest.param(
            "    while condition:\n        pass\n",
            ("unresolved_reachability",),
            id="loop-may-skip",
        ),
        pytest.param(
            "    if condition:\n        while True:\n            pass\n",
            ("unresolved_reachability",),
            id="unresolved-branch",
        ),
        pytest.param(
            "    with condition:\n        return None\n",
            ("unresolved_reachability",),
            id="unsupported-compound-predecessor",
        ),
        pytest.param(
            "    for item in items:\n        break\n"
            '        value = unused["legacy_id"]\n',
            ("unresolved_reachability",),
            id="break-ends-own-block",
        ),
        pytest.param(
            "    for item in items:\n        continue\n"
            '        value = unused["legacy_id"]\n',
            ("unresolved_reachability",),
            id="continue-ends-own-block",
        ),
        pytest.param(
            "    for item in items:\n        if condition:\n            continue\n"
            '        value = unused["legacy_id"]\n',
            ("unverified_response_origin", "unresolved_reachability"),
            id="conditional-continue",
        ),
    ],
)
def test_applies_terminal_statements_to_their_own_block(
    tmp_path: Path,
    changes: tuple[Change, ...],
    before_fetch: str,
    reasons: tuple[str, ...],
) -> None:
    _write_adapter(
        tmp_path,
        "def fetch(client, condition, items, unused):\n"
        f"{before_fetch}"
        '    response = client.get("/payment")\n'
        "    payload = response.json()\n"
        '    return payload["legacy_id"]\n',
    )
    impacts = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert tuple(impact.reason for impact in impacts) == reasons
    assert tuple(impact.status for impact in impacts) == tuple(
        "observed" if reason == "literal_dictionary_subscript" else "unknown"
        for reason in reasons
    )
    if "unresolved_reachability" in reasons:
        assert impacts[-1].expression == 'payload["legacy_id"]'


def test_new_response_bindings_do_not_reset_reachability(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(
        tmp_path,
        """
        def fetch(client, condition):
            first = client.get("/payment")
            first_payload = first.json()
            while condition:
                pass
            second = client.get("/payment")
            second_payload = second.json()
            amount = second_payload["amount"]
            return amount, second_payload["legacy_id"]
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert impact.status == "unknown"
    assert impact.reason == "unresolved_reachability"
    assert impact.expression == 'second_payload["legacy_id"]'


def test_generator_is_outside_supported_repair_grammar(
    tmp_path: Path, changes: tuple[Change, ...]
) -> None:
    _write_adapter(
        tmp_path,
        """
        def fetch(client):
            response = client.get("/payment")
            payload = response.json()
            return payload["legacy_id"]
            yield
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        "unknown",
        "unresolved_reachability",
        'payload["legacy_id"]',
    )


@pytest.mark.parametrize(
    ("predecessor", "reason"),
    [
        pytest.param("1 / 0", "unresolved_reachability", id="division-expression"),
        pytest.param("unused = 1 / 0", "unresolved_reachability", id="division-rhs"),
        pytest.param(
            "unused: int = 1 / 0", "unresolved_reachability", id="annotated-rhs"
        ),
        pytest.param("2 + 3", "unresolved_reachability", id="ordinary-arithmetic"),
        pytest.param(
            'unused = {"value": [2 + 3]}',
            "unresolved_reachability",
            id="nested-evaluated-expression",
        ),
        pytest.param("helper()", "unresolved_reachability", id="arbitrary-call"),
        pytest.param("missing", "unresolved_reachability", id="unproven-name"),
        pytest.param(
            "sink[helper()] = 0", "unresolved_reachability", id="assignment-target"
        ),
        pytest.param(
            "sink[helper()]: int", "unresolved_reachability", id="annotation-target"
        ),
        pytest.param("(unused := 0)", "unresolved_reachability", id="named-expression"),
        pytest.param(
            "if False:\n    global unused\nunused = 0",
            "unresolved_reachability",
            id="global-not-local-assignment",
        ),
        pytest.param(
            "def local(value=helper()):\n    pass",
            "unresolved_reachability",
            id="nested-default",
        ),
        pytest.param(
            "def local() -> helper():\n    pass",
            "unresolved_reachability",
            id="nested-signature-annotation",
        ),
        pytest.param(
            "@helper()\ndef local():\n    pass",
            "unresolved_reachability",
            id="nested-decorator",
        ),
        pytest.param(
            "pass\nnote: helper()\nextra = [0, {1: None}]\ncopy = extra\n"
            "if not condition:\n    return None\nif False:\n    helper()\n"
            "def local():\n    helper()",
            "literal_dictionary_subscript",
            id="benign-statements-and-tests",
        ),
        pytest.param(
            "False and helper()\nTrue or helper()",
            "literal_dictionary_subscript",
            id="short-circuited-unsupported-predecessor",
        ),
    ],
)
def test_predecessor_evaluation_grammar(tmp_path, changes, predecessor, reason):
    path = _write_adapter(
        tmp_path,
        "def fetch(client, condition, helper, sink):\n"
        f"{indent(predecessor, '    ')}\n"
        '    response = client.get("/payment")\n'
        "    payload = response.json()\n"
        '    return payload["legacy_id"]\n',
    )
    compile(path.read_bytes(), str(path), "exec")
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        "observed" if reason == "literal_dictionary_subscript" else "unknown",
        reason,
        'payload["legacy_id"]',
    )


@pytest.mark.parametrize(
    "expression",
    [
        'lambda: payload["legacy_id"]',
        '(payload["legacy_id"] for _ in items)',
        '{"key": (payload["legacy_id"], 2 + 3)}',
        'payload.get("legacy_id", 1 / 0)',
    ],
)
def test_matching_reads_in_unsupported_expressions_are_unknown(
    tmp_path, changes, expression
):
    _write_adapter(
        tmp_path,
        f"""
        def fetch(client, items):
            response = client.get("/payment")
            payload = response.json()
            return {expression}
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason) == ("unknown", "unverified_response_origin")
    assert impact.expression is not None and '"legacy_id"' in impact.expression


@pytest.mark.parametrize(
    ("request_prefix", "json_prefix", "status"),
    [
        ("await ", "", "observed"),
        ("", "", "unknown"),
        ("await ", "await ", "unknown"),
    ],
)
def test_async_binding_awaits_only_the_registered_request(
    tmp_path, changes, request_prefix, json_prefix, status
):
    _write_adapter(
        tmp_path,
        f"""
        async def fetch(client):
            response = {request_prefix}client.get("/payment")
            pass
            payload = {json_prefix}response.json()
            note: never_evaluated()
            return payload["legacy_id"]
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.expression) == (status, 'payload["legacy_id"]')


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("payload", "unresolved_reachability"),
        ("False or payload", "unresolved_reachability"),
        ("True and payload", "unresolved_reachability"),
        ("payload or False", "unresolved_reachability"),
        ("payload and True", "unresolved_reachability"),
        ("False or (True and payload)", "unresolved_reachability"),
        ("True and False", "literal_dictionary_subscript"),
        ("True or payload", "literal_dictionary_subscript"),
        ("False and payload", "literal_dictionary_subscript"),
    ],
)
def test_boolean_operand_eligibility_for_fallthrough(tmp_path, changes, value, reason):
    _write_adapter(
        tmp_path,
        f"""
        def fetch(client):
            response = client.get("/payment")
            payload = response.json()
            alias = {value}
            return payload["legacy_id"]
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        "observed" if reason == "literal_dictionary_subscript" else "unknown",
        reason,
        'payload["legacy_id"]',
    )


@pytest.mark.parametrize(
    "expression",
    [
        'False or payload["legacy_id"]',
        'payload["legacy_id"] or False',
        'True and payload["legacy_id"]',
        'payload["detail"]["flag"] and payload["legacy_id"]',
    ],
)
def test_literal_key_subscripts_are_supported_boolean_operands(
    tmp_path, changes, expression
):
    _write_adapter(
        tmp_path,
        f"""
        def fetch(client):
            response = client.get("/payment")
            payload = response.json()
            return {expression}
        """,
    )
    (impact,) = _analyze(changes, tmp_path, {OPERATION: ADAPTER})
    assert (impact.status, impact.reason, impact.expression) == (
        "observed",
        "literal_dictionary_subscript",
        'payload["legacy_id"]',
    )
