"""Independent policy verification of provider proposals."""

import ast
from dataclasses import dataclass
from difflib import SequenceMatcher, unified_diff
from hashlib import sha256
from pathlib import Path

from schemashield._local_files import (
    MAX_INPUT_BYTES,
    InputFileError,
    read_registered_file,
)
from schemashield._validation_bundle import ADAPTER_PATH, CONTRACT_V1, CONTRACT_V2
from schemashield.repair import (
    Proposal,
    RepairContext,
    RepairRejected,
    literal_replacement,
    read_adapter,
    read_hint,
)

MAX_CHANGED_LINES = 50


class PolicyRejected(ValueError):
    """The proposal violates repair policy or uses stale inputs."""


@dataclass(frozen=True, slots=True)
class VerifiedCandidate:
    proposal: Proposal
    diff: str
    changed_lines: int


def verify_candidate(
    workspace: Path, context: RepairContext, proposal: Proposal
) -> VerifiedCandidate:
    if not isinstance(proposal, Proposal) or proposal.relative_path != ADAPTER_PATH:
        raise PolicyRejected("proposal must target the single authorized adapter")
    if (
        not isinstance(proposal.content, bytes)
        or len(proposal.content) > MAX_INPUT_BYTES
    ):
        raise PolicyRejected("candidate must contain at most 1 MiB of source bytes")
    if sha256(proposal.content).hexdigest() != proposal.candidate_sha256:
        raise PolicyRejected("candidate hash does not identify the proposed bytes")

    try:
        source = read_adapter(workspace)
        hint, hint_hash = read_hint(workspace)
        contract_hashes = tuple(
            sha256(
                read_registered_file(
                    workspace,
                    path,
                    directory=("demo", "providers", "contracts"),
                    suffix=".json",
                )
            ).hexdigest()
            for path in (CONTRACT_V1, CONTRACT_V2)
        )
    except (OSError, InputFileError, RepairRejected) as exc:
        raise PolicyRejected("trusted inputs cannot be read safely") from exc
    if source != context.source or sha256(source).hexdigest() != proposal.source_sha256:
        raise PolicyRejected("adapter source hash is stale or incorrect")
    if (hint, hint_hash) != (context.hint, context.hint_sha256):
        raise PolicyRejected("trusted migration hint changed")
    if (
        contract_hashes != (hint.old_contract_sha256, hint.target_contract_sha256)
        or (proposal.old_contract_sha256, proposal.target_contract_sha256)
        != contract_hashes
    ):
        raise PolicyRejected("contract hashes are stale or incorrect")

    try:
        expected_edit, expected_bytes, expected_ast = literal_replacement(context)
        if proposal.edit != expected_edit:
            raise PolicyRejected(
                "expected original expression or replacement does not match"
            )
        if proposal.content != expected_bytes:
            raise PolicyRejected(
                "candidate changes bytes outside the authorized literal key"
            )
        candidate_ast = ast.parse(proposal.content.decode("utf-8"))
    except (UnicodeError, SyntaxError, RecursionError, RepairRejected) as exc:
        raise PolicyRejected("unable to verify candidate syntax") from exc
    if ast.dump(candidate_ast) != ast.dump(expected_ast):
        raise PolicyRejected("candidate changes AST outside the authorized literal key")
    old_lines = source.decode("utf-8").splitlines(keepends=True)
    new_lines = proposal.content.decode("utf-8").splitlines(keepends=True)
    changed = sum(
        (old_end - old_start) + (new_end - new_start)
        for kind, old_start, old_end, new_start, new_end in SequenceMatcher(
            None, old_lines, new_lines
        ).get_opcodes()
        if kind != "equal"
    )
    if not 0 < changed <= MAX_CHANGED_LINES:
        raise PolicyRejected("candidate exceeds the changed-line budget")
    diff = "".join(
        unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{ADAPTER_PATH}",
            tofile=f"b/{ADAPTER_PATH}",
        )
    )
    return VerifiedCandidate(proposal, diff, changed)
