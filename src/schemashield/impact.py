"""Locate evidence in allowlisted consumer source using Python's AST."""

import ast
import io
import tokenize
from collections import Counter, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Literal, TypeAlias, TypeVar

from schemashield._local_files import InputFileError, read_registered_file
from schemashield.comparison import Change
from schemashield.contract_types import Contract, Operation, OperationKey

_Origin: TypeAlias = Literal["response", "payload"]
_Node = TypeVar("_Node", bound=ast.AST)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_TERMINATORS = (ast.Return, ast.Raise, ast.Break, ast.Continue)
_LOCALIZABLE_CHANGES = frozenset(
    {
        "response_field_removed",
        "primitive_type_changed",
        "response_field_requirement_changed",
    }
)


class _Flow(Enum):
    FALLTHROUGH = auto()
    EXIT = auto()
    UNRESOLVED = auto()


@dataclass(frozen=True, slots=True)
class _RequestContext:
    operation: OperationKey
    constants: Mapping[str, str]
    parameters: frozenset[str]
    is_async: bool


@dataclass(frozen=True, slots=True)
class Impact:
    change_id: str
    status: Literal["observed", "unknown"]
    relative_path: str | None
    line: int | None
    expression: str | None
    reason: str
    evidence: str


@dataclass(frozen=True, slots=True)
class _Read:
    node: ast.Subscript | ast.Call
    verified_origin: bool
    supported_path: bool

    @property
    def verified(self) -> bool:
        return self.verified_origin and self.supported_path


@dataclass(slots=True)
class _Source:
    lines: list[bytes]
    literal: dict[tuple[str, ...], list[_Read]] = field(default_factory=dict)
    dynamic: dict[tuple[str, ...], _Read] = field(default_factory=dict)

    def expression(self, node: ast.Subscript | ast.Call) -> str:
        assert node.end_lineno is not None and node.end_col_offset is not None
        start, end = node.lineno - 1, node.end_lineno - 1
        if start == end:
            raw = self.lines[start][node.col_offset : node.end_col_offset]
        else:
            raw = b"\n".join(
                [
                    self.lines[start][node.col_offset :],
                    *self.lines[start + 1 : end],
                    self.lines[end][: node.end_col_offset],
                ]
            )
        return raw.decode("utf-8")


def _bound_names(tree: ast.AST) -> Iterable[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            yield node.id
        elif isinstance(node, ast.arg):
            yield node.arg
        elif (
            isinstance(
                node,
                (
                    *_FUNCTIONS,
                    ast.ClassDef,
                    ast.MatchAs,
                    ast.MatchStar,
                    ast.ExceptHandler,
                ),
            )
            and node.name is not None
        ):
            yield node.name
        elif isinstance(node, ast.MatchMapping) and node.rest is not None:
            yield node.rest
        elif isinstance(node, ast.alias):
            yield node.asname or node.name.split(".")[0]
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            yield from node.names


def _assignment(statement: ast.stmt) -> tuple[str, ast.expr] | None:
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        if isinstance(statement.targets[0], ast.Name):
            return statement.targets[0].id, statement.value
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
        if statement.value is not None:
            return statement.target.id, statement.value
    return None


def _literal(node: ast.expr) -> str | None:
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else None
    )


def _request_call(node: ast.Call, context: _RequestContext) -> bool:
    if (
        not isinstance(node.func, ast.Attribute)
        or node.func.attr != context.operation[0].lower()
        or not isinstance(node.func.value, ast.Name)
        or node.func.value.id not in context.parameters
    ):
        return False
    if len(node.args) != 1 or node.keywords:
        return False
    target = node.args[0]
    path = (
        context.constants.get(target.id)
        if isinstance(target, ast.Name)
        else _literal(target)
    )
    return path == context.operation[1]


def _origin(
    value: ast.expr,
    context: _RequestContext,
    bindings: Mapping[str, _Origin],
) -> _Origin | None:
    awaited = isinstance(value, ast.Await)
    if isinstance(value, ast.Await):
        value = value.value
    if not isinstance(value, ast.Call):
        return None
    if _request_call(value, context):
        return "response" if awaited == context.is_async else None
    if (
        not awaited
        and isinstance(value.func, ast.Attribute)
        and value.func.attr == "json"
        and isinstance(value.func.value, ast.Name)
        and bindings.get(value.func.value.id) == "response"
        and not value.args
        and not value.keywords
    ):
        return "payload"
    return None


def _read(
    node: ast.AST,
    context: _RequestContext,
) -> tuple[ast.Subscript | ast.Call, ast.expr, tuple[str | None, ...]] | None:
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
        base, key = node.value, node.slice
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and not _request_call(node, context)
    ):
        base, key = node.func.value, node.args[0]
    else:
        return None
    keys = [_literal(key)]
    while isinstance(base, ast.Subscript):
        keys.append(_literal(base.slice))
        base = base.value
    return node, base, tuple(reversed(keys))


def _payload_value(node: ast.expr, bindings: Mapping[str, _Origin]) -> bool:
    """Recognize a tracked payload root or a literal-key path from that root."""
    if isinstance(node, ast.Name):
        return bindings.get(node.id) == "payload"
    return (
        isinstance(node, ast.Subscript)
        and _payload_value(node.value, bindings)
        and _literal(node.slice) is not None
    )


def _boolean_operands(node: ast.BoolOp) -> Iterable[ast.expr]:
    """Retain operands up to and including any literal short circuit."""
    for operand in node.values:
        yield operand
        if isinstance(operand, ast.Constant) and bool(operand.value) == isinstance(
            node.op, ast.Or
        ):
            break


def _safe_value(
    node: ast.expr | None, bindings: Mapping[str, _Origin], known_names: set[str]
) -> bool:
    """Allow only modeled evaluation, without letting tracked objects escape."""
    if node is None or isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        return node.id in known_names and node.id not in bindings
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_safe_value(child, bindings, known_names) for child in node.elts)
    if isinstance(node, ast.BoolOp):
        return all(
            isinstance(value, ast.Constant)
            or (isinstance(value, ast.Subscript) and _payload_value(value, bindings))
            for value in _boolean_operands(node)
        )
    if isinstance(node, ast.Dict):
        return all(isinstance(key, ast.Constant) for key in node.keys) and all(
            _safe_value(value, bindings, known_names) for value in node.values
        )
    if isinstance(node, ast.Subscript):
        return _payload_value(node, bindings)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        receiver = node.func.value
        if node.func.attr == "raise_for_status":
            return (
                isinstance(receiver, ast.Name)
                and bindings.get(receiver.id) == "response"
                and not node.args
                and not node.keywords
            )
        if node.func.attr == "get" and _payload_value(receiver, bindings):
            return (
                1 <= len(node.args) <= 2
                and not node.keywords
                and _literal(node.args[0]) is not None
                and all(
                    _safe_value(arg, bindings, known_names) for arg in node.args[1:]
                )
            )
    return False


def _parameter_test(node: ast.expr, parameters: frozenset[str]) -> bool:
    """Recognize simple tests whose outcome depends on a stable argument."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        node = node.operand
    if isinstance(node, ast.Name):
        return node.id in parameters
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.Is, ast.IsNot))
        and isinstance(node.left, ast.Name)
        and node.left.id in parameters
        and isinstance(node.comparators[0], ast.Constant)
        and (
            node.comparators[0].value is None or type(node.comparators[0].value) is bool
        )
    )


def _inert_statement(node: ast.AST) -> bool:
    return isinstance(node, ast.Pass) or (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.value is None
    )


def _statement_flow(
    node: ast.AST,
    parameters: frozenset[str] = frozenset(),
    *,
    supported_evaluation: bool = False,
) -> _Flow:
    """Summarize continuation using the supported statement grammar."""
    if isinstance(node, _TERMINATORS):
        return _Flow.EXIT
    if supported_evaluation or _inert_statement(node):
        return _Flow.FALLTHROUGH
    if isinstance(node, ast.If):
        if isinstance(node.test, ast.Constant):
            branch = node.body if node.test.value else node.orelse
            return _block_flow(branch, parameters)
        branches = {
            _block_flow(node.body, parameters),
            _block_flow(node.orelse, parameters),
        }
        if branches == {_Flow.EXIT}:
            return _Flow.EXIT
        if _Flow.UNRESOLVED not in branches and _parameter_test(node.test, parameters):
            return _Flow.FALLTHROUGH
    if isinstance(node, (ast.Try, ast.TryStar)):
        if _block_flow(node.finalbody, parameters) is _Flow.EXIT:
            return _Flow.EXIT
    if isinstance(node, _FUNCTIONS):
        args = node.args
        if (
            not node.decorator_list
            and node.returns is None
            and not getattr(node, "type_params", ())
            and not (
                args.posonlyargs
                or args.args
                or args.kwonlyargs
                or args.vararg
                or args.kwarg
            )
        ):
            return _Flow.FALLTHROUGH
    return _Flow.UNRESOLVED


def _block_flow(statements: Iterable[ast.stmt], parameters: frozenset[str]) -> _Flow:
    flow = _Flow.FALLTHROUGH
    for statement in statements:
        outcome = _statement_flow(statement, parameters)
        if outcome is _Flow.EXIT:
            return outcome
        if outcome is _Flow.UNRESOLVED:
            flow = outcome
    return flow


def _through_terminal(nodes: Iterable[_Node]) -> Iterable[_Node]:
    for node in nodes:
        yield node
        if _statement_flow(node) is _Flow.EXIT:
            break


def _possible_read_nodes(statement: ast.stmt) -> Iterable[ast.AST]:
    """Walk potential reads in a function, retaining uncertain nested evidence."""
    pending: deque[ast.AST] = deque([statement])
    while pending:
        node = pending.popleft()
        if isinstance(node, ast.ClassDef):
            # Class annotations have different evaluation rules. The enclosing
            # statement already makes all reads here unverified.
            yield from ast.walk(node)
            continue
        yield node
        if isinstance(node, ast.AnnAssign):
            # An expression target can evaluate its receiver and index even
            # without an RHS. Function-local annotations are unevaluated.
            pending.append(node.target)
            if node.value is not None:
                pending.append(node.value)
        elif isinstance(node, ast.BoolOp):
            pending.extend(_boolean_operands(node))
        else:
            for _, value in ast.iter_fields(node):
                if isinstance(value, ast.AST):
                    pending.append(value)
                elif isinstance(value, list):
                    children = (item for item in value if isinstance(item, ast.AST))
                    pending.extend(_through_terminal(children))


def _scan_function(
    source: _Source,
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    operation: OperationKey,
    module_constants: Mapping[str, str],
) -> None:
    writes = Counter(_bound_names(function))
    constants = {
        name: value for name, value in module_constants.items() if name not in writes
    }
    args = function.args
    parameters = frozenset(
        arg.arg
        for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)
        if writes[arg.arg] == 1
    )
    context = _RequestContext(
        operation, constants, parameters, isinstance(function, ast.AsyncFunctionDef)
    )
    external_names = {
        name
        for node in ast.walk(function)
        if isinstance(node, (ast.Global, ast.Nonlocal))
        for name in node.names
    }
    known_names = set(parameters) | constants.keys()
    bindings: dict[str, _Origin] = {}
    # Even a lexically present yield changes how the function is invoked.
    reachability = (
        _Flow.UNRESOLVED
        if any(
            isinstance(node, (ast.Yield, ast.YieldFrom)) for node in ast.walk(function)
        )
        else _Flow.FALLTHROUGH
    )
    for statement in function.body:
        assignment = _assignment(statement)
        origin = None
        supported_evaluation = False
        if assignment is not None and assignment[0] not in external_names:
            _, value = assignment
            origin = _origin(value, context, bindings)
            supported_evaluation = origin is not None or _safe_value(
                value, bindings, known_names
            )
        elif isinstance(statement, (ast.Expr, ast.Return)):
            supported_evaluation = _safe_value(statement.value, bindings, known_names)
        for node in _possible_read_nodes(statement):
            read = _read(node, context)
            if read is None:
                continue
            expression, base, keys = read
            match = _Read(
                expression,
                verified_origin=(
                    supported_evaluation
                    and isinstance(base, ast.Name)
                    and bindings.get(base.id) == "payload"
                ),
                supported_path=reachability is _Flow.FALLTHROUGH,
            )
            prefix: list[str] = []
            for key in keys:
                if key is None:
                    source.dynamic.setdefault(tuple(prefix), match)
                    break
                prefix.append(key)
            else:
                source.literal.setdefault(tuple(prefix), []).append(match)

        flow = _statement_flow(
            statement, parameters, supported_evaluation=supported_evaluation
        )
        if flow is _Flow.EXIT:
            break
        if flow is _Flow.UNRESOLVED:
            # Fresh response bindings must not certify an unresolved path.
            reachability = flow

        # A write outside a simple local binding, alias escape, unknown call,
        # or control flow can change any tracked value. Discard the whole chain.
        if origin == "response" or (
            not supported_evaluation and not _inert_statement(statement)
        ):
            bindings.clear()
        if assignment is not None:
            name, _ = assignment
            bindings.pop(name, None)
            if supported_evaluation:
                known_names.add(name)
            if writes[name] == 1 and origin is not None:
                bindings[name] = origin


def _parse_source(raw: bytes, operation: OperationKey) -> _Source:
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    if encoding not in {"utf-8", "utf-8-sig"}:
        raise InputFileError("adapter source must be UTF-8")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    module = ast.parse(text)
    counts = Counter(_bound_names(module))
    constants: dict[str, str] = {}
    for statement in module.body:
        if (assignment := _assignment(statement)) is not None:
            name, value = assignment
            if counts[name] == 1 and (literal := _literal(value)) is not None:
                constants[name] = literal

    source = _Source(text.encode("utf-8").split(b"\n"))
    for statement in module.body:
        if isinstance(statement, _FUNCTIONS):
            _scan_function(source, statement, operation, constants)
    return source


def _unknown(
    change: Change, reason: str, evidence: str, path: str | None = None
) -> Impact:
    return Impact(change.id, "unknown", path, None, None, reason, evidence)


def has_unique_representation(change: Change, operation: Operation | None) -> bool:
    if (
        operation is None
        or operation.issues
        or operation.responses.keys() != {change.status}
    ):
        return False
    response = operation.responses[change.status]
    return response.content.keys() == {change.media_type}


def _impacts_for_field(
    change: Change, path: str, source: _Source, operation: Operation | None
) -> Iterable[Impact]:
    assert change.operation is not None
    method, endpoint = change.operation
    unique = has_unique_representation(change, operation)
    for read in source.literal.get(change.field, ()):
        is_subscript = isinstance(read.node, ast.Subscript)
        if not read.supported_path:
            yield Impact(
                change.id,
                "unknown",
                path,
                read.node.lineno,
                source.expression(read.node),
                "unresolved_reachability",
                "The literal key matches, but the supported control-flow rules "
                "cannot establish that the read may execute",
            )
            continue
        if read.verified and not unique:
            yield Impact(
                change.id,
                "unknown",
                path,
                read.node.lineno,
                source.expression(read.node),
                "ambiguous_response_representation",
                "The JSON read does not select a unique declared "
                "response status and media type",
            )
            continue
        yield Impact(
            change.id,
            "observed" if read.verified else "unknown",
            path,
            read.node.lineno,
            source.expression(read.node),
            (
                "literal_dictionary_subscript"
                if is_subscript
                else "literal_dictionary_get"
            )
            if read.verified
            else "unverified_response_origin",
            f"Literal key read from {method} {endpoint} JSON with one declared "
            f"response representation ({change.status} {change.media_type})"
            if read.verified
            else "The literal key matches, but its response origin is ambiguous",
        )
    for length in range(len(change.field), -1, -1):
        if (read := source.dynamic.get(change.field[:length])) is not None:
            evidence = "A computed key prevents a static field match"
            if not read.supported_path:
                evidence = (
                    "The key is computed and the read's reachability is unresolved"
                )
            elif not read.verified:
                evidence = "Both the computed key and response origin are ambiguous"
            yield Impact(
                change.id,
                "unknown",
                path,
                read.node.lineno,
                source.expression(read.node),
                "dynamic_dictionary_key",
                evidence,
            )
            return
    if change.field not in source.literal:
        yield _unknown(
            change,
            "no_literal_match",
            "No matching literal read was established by the AST",
            path,
        )


def read_impact_source(workspace: Path, path: str) -> bytes | str:
    try:
        return read_registered_file(
            workspace, path, directory=("demo", "consumer"), suffix=".py"
        )
    except InputFileError as exc:
        return str(exc)
    except OSError:
        return "Adapter source could not be opened safely"


def analyze_impacts(
    changes: Iterable[Change],
    workspace: Path,
    registry: Mapping[OperationKey, str],
    *,
    contract: Contract,
    adapter_sources: Mapping[str, bytes | str] | None = None,
) -> tuple[Impact, ...]:
    """Analyze relevant response changes using only the registry's adapter paths."""
    results: list[Impact] = []
    parsed: dict[tuple[OperationKey, str], _Source | str] = {}
    for change in changes:
        if change.classification == "compatible":
            continue
        if (
            change.operation is None
            or change.section != "response"
            or change.status is None
            or not change.status.startswith("2")
            or change.media_type != "application/json"
            or change.kind not in _LOCALIZABLE_CHANGES
            or not change.field
        ):
            results.append(
                _unknown(
                    change,
                    "unsupported_impact_kind",
                    "This change requires consumer review",
                )
            )
            continue
        path = registry.get(change.operation)
        if path is None:
            results.append(
                _unknown(
                    change,
                    "unregistered_operation",
                    "No adapter is registered for this operation",
                )
            )
            continue
        key = (change.operation, path)
        if key not in parsed:
            raw = (
                adapter_sources[path]
                if adapter_sources is not None and path in adapter_sources
                else read_impact_source(workspace, path)
            )
            try:
                parsed[key] = (
                    raw
                    if isinstance(raw, str)
                    else _parse_source(raw, change.operation)
                )
            except InputFileError as exc:
                parsed[key] = str(exc)
            except (SyntaxError, UnicodeError, RecursionError):
                parsed[key] = "Adapter source could not be parsed as Python"
        source = parsed[key]
        if isinstance(source, str):
            results.append(_unknown(change, "adapter_unavailable", source))
        else:
            results.extend(
                _impacts_for_field(
                    change, path, source, contract.operations.get(change.operation)
                )
            )
    return tuple(results)


def inspect_response_field(
    change: Change, path: str, source: bytes, *, contract: Contract
) -> tuple[Impact, ...]:
    """Recheck a known localizable change against one authorized source snapshot."""
    if change.operation is None:
        raise ValueError("response-field impact requires an operation")
    return tuple(
        _impacts_for_field(
            change,
            path,
            _parse_source(source, change.operation),
            contract.operations.get(change.operation),
        )
    )
