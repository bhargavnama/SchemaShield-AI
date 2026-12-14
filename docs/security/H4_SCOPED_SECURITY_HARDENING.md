# H4 scoped security hardening

Historical review commands that reference earlier Git commits require the private development history. Use the [current setup](../../README.md#setup) for the source snapshot.

H4 starts at independently accepted H3 commit `dea97209997df267bf105c0879b0b34e766618b6`. H2.4 and H1.1 were independently accepted at `804c44f35c6c47270f1258335c9c38d66cce1c15` and `a7cd50882a23ed54e9830032d584a08d425f683a`. Release approval and independent H4 acceptance remain pending.

## Findings and disposition

| Finding | Accepted baseline behavior | H4 disposition and evidence |
| --- | --- | --- |
| S-02 Filesystem races | Descriptor-relative no-follow access, content hashes, atomic replacement and a workspace lock protected cooperating operations. Separate reads and metadata checks left a file-identity gap. | **Implemented and verified.** The replacement path ties bytes to no-follow descriptor metadata and checks the current and staged file identities before rename. Tests refuse a same-byte inode replacement and a stale source before approval. The residual external-writer race is bounded by the trust model below. |
| S-03 Validation receipts | Candidate receipts bound the bundle, candidate and selected runtime evidence. Several inspect fields were only partially checked, and the receipt and audit checksum shared SQLite. | **Implemented and verified.** Receipt schema 2 checks mode, scope, image, fixture, named outcomes, inspect and runtime controls, deadlines and cleanup. Thirty negative approval/apply cases recompute the receipt and audit checksums. A historical applied incident still verifies read-only and rolls back. |
| S-04 Image provenance | The runner already resolved the tag once, created by ID and verified the container's image. The harness checked the trusted image bundle and fixtures. | **Implemented and verified.** Existing by-ID execution and stale-bundle rejection were retained. The versioned receipt binds the inspected container image ID, Linux platform and fixture. Both existing images passed without a rebuild. |
| S-05 Interrupted Docker resources | H3 used process-local cleanup and container auto-removal after exit. A real SIGKILL immediately after Docker create left the container in `created` state. The probe removed its own container using the full ID returned by Docker. | **Implemented and verified.** Real subprocess interruptions after create, while running, and after successful execution yielded `removed`, `removed` and `absent`. Reopening SQLite recorded interrupted/failed without a receipt, approval or mutation. The Docker container inventory and a disposable unrelated container were preserved in each regression. |
| S-06 Bounded requests and evidence | FastAPI could parse an oversized body before any application byte check. Incident and event routes returned whole lists. Repeated audit records accumulated. | **Implemented and verified.** The API bounds actual received POST bytes before parsing. Keyset pages expose authorized history, including repeated mutations. New persisted diagnostic and evidence fields have explicit byte limits. Chromium exercised both history pagers and the full lifecycle. |
| S-07 Operational failures | Raw Docker command output and some filesystem exceptions could reach details or evidence. | **Implemented and verified.** Responses retain stable failure categories and the trusted test transcript. Synthetic Docker and filesystem markers are suppressed. Authorized source diffs and historical evidence remain visible as text. |
| H3 reporting | A disconnected local runtime produced two `runtime_unavailable` cases and exit 3 while the validation-side infrastructure counter read zero. | **Implemented and verified.** Schema 3 reports inference and validation infrastructure failures separately. A reserved, non-listening loopback socket produced 2 inference failures, 0 validation failures and the same exit 3 with the real baseline and deterministic Docker checks. |

## Docker recovery protocol

Each workspace has a private `.schemashield/validation.lock` and at most one `validation-resource.json`, limited to 1 KiB. The protocol generates a random 128-bit attempt identifier and derives a workspace identity from the resolved path, device and inode. It atomically publishes and syncs the intent before staging the private mount or invoking Docker creation. The next journal state records the resolved image ID and records the daemon-issued full container ID as soon as creation is acknowledged. Docker receives the generated name, both ownership labels, a read-only bind to the attempt's staging file and the inspected immutable image ID. The create client inherits the validation lease until it exits. Incident operations acquire the workspace lock before the validation lock. Standalone repair and recovery use only the validation lock.

Reconciliation looks up the recorded full ID, or the exact generated name during the unacknowledged create window. It verifies the name, full ID where available, image ID, both owner labels and attempt-specific mount before deleting by full container ID. A successful exact Docker listing confirms absence when inspect or removal cannot find an object. A missing prepared attempt is cleared without contacting Docker because creation cannot begin in that state. An unacknowledged absence is held for up to 60 seconds from the start of creation before clearing it. A mismatched or unavailable daemon response leaves the record for a later retry. This is a local-daemon grace period. A daemon that accepts a create and delays its observable result beyond that period can still leave a container requiring owner review.

After confirmed removal or absence, the runner clears its private staged source and journal and syncs the runtime directory. Recovery after normal auto-removal is idempotent. Startup marks interrupted incident validation failed even if resource recovery remains unresolved, and records the recovery status in the interruption event. Neither recovery nor resource cleanup changes the adapter, approves a candidate or creates a passing validation.

To retry cleanup after Docker returns, run the following against the disposable workspace that owns the resource.

```sh
.venv/bin/python -m schemashield.cli recover-validation --workspace "$workspace"
```

The command returns exit 0 for `idle`, `removed` or `absent` and exit 1 for `active`, `pending`, `unavailable`, `mismatch` or `storage_error`. Wait for an active operation to finish. Retry pending cleanup after the grace period and unavailable cleanup after the daemon returns. For a persistent mismatch or storage error, inspect that workspace's record and the exact container metadata locally before taking any manual action. Keep the workspace and its journal until recovery is resolved. A moved or copied workspace cannot claim the original record.

## Receipt schema and image trust

Schema 2 reuses the current SQLite layout. The candidate row, attempt row, receipt and validation audit event agree on incident, candidate, attempt and artifact hashes. For successful modes the runner checks the named harness checks and exact synthetic outcomes. Candidate checks both providers, original v1 output, original v2 missing-field behavior and candidate v2 output. Baseline and restored check the two providers and the original v1/v2 behavior. Applied checks provider v2 and the applied adapter's canonical output. Approval and application use the same candidate contract. Only a candidate receipt scoped to that incident and candidate can authorize a new transition.

The receipt binds the fixture, bundle, resolved and inspected container image, Linux architecture, fixed watchdog command, 60-second host deadline, sandbox configuration, runtime control observations, outcome, exit status, capture completeness and confirmed cleanup. The runtime verifies capabilities, seccomp, no-new-privileges, read-only mounts and scratch restrictions, loopback traffic and the Docker socket boundary. The database checksum detects inconsistent records within the trusted SQLite store. An owner who can rewrite the whole database can also rewrite its checksums and audit events.

Older receipts remain viewable with their original fields. Start a new incident and run validation again to obtain current evidence before a new approval or apply. A previously applied incident keeps its journal-based rollback and pending-intent reconciliation. Its read-only post-apply check can still run against a fresh trusted reference and produces a separate current verification receipt.

The primary trusted bundle is `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad`. The holdout bundle is `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e`. Reused Linux ARM64 image IDs were `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` and `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07`. The daemon and local builds remain trusted. Clean builds and their prerequisite cache or package access are documented in the README. [Primary build](../../README.md#validate-the-deterministic-repair-in-docker) · [Holdout build](../../README.md#run-the-labeled-benchmark)

## Limits, operator evidence and storage

| Item | Bound or behavior |
| --- | --- |
| POST body | 4,096 actual received bytes. Oversized declared lengths can be refused early. Missing or short lengths still require counting streamed bytes. HTTP 413 reports `body_too_large`. |
| Incident list | 25 by default, maximum 100. Newest first by (creation time, UUID). |
| Audit list | 20 by default, maximum 25. Ascending event sequence by default, with `order=desc` for newest first. |
| Mutation detail and list | Incident detail shows the newest 25 non-completed rows and up to two completed rows. Full mutation pages default to 25, maximum 100, newest first. |
| Pagination | Array bodies retain the prior format. Follow `X-SchemaShield-Next-Cursor` as the next `after` parameter while keeping the incident ID and any `order` fixed. The dashboard keeps one visible page of each history. |
| Newly persisted evidence | 256 KiB aggregate diagnostics, 64 KiB candidate diff, 96 KiB per validation or audit JSON payload, and 256 bytes for the API version text. Invalid or oversized evidence is refused without storing a silently truncated record. |
| Docker and local model | 64 KiB subprocess capture, 32 KiB model response, and the existing two-attempt and model telemetry bounds. Docker operational output stays transient. The displayed validation log is the projected harness transcript with named evidence. |
| Historical storage | New limits apply to newly written evidence. Historical rows remain readable, including previously large individual payloads. SQLite grows as incidents and repeated evidence accumulate. Keep the private workspace and back it up offline if its history matters. Monitor disk use and use fresh disposable workspaces for separate runs. |

The operator's source diff, named assertions and audit evidence are intentional disclosures. A failed Docker phase reports a bounded category and a stable message. Raw Docker stderr, exception paths and framework request input echoes do not appear in newly generated API errors or Docker receipts. Recovery investigation uses the operator's local Docker tools against the exact recorded resource. Historical evidence is left intact.

## Filesystem and database boundary

The owner account, workspace directory and its parents, SQLite file and sidecars, local filesystem and Docker socket are trusted. Cooperating writers hold the workspace lock. Descriptor-relative no-follow operations reject symlinks, and reads associate bytes with a single-linked regular inode. Mutation still uses a same-directory atomic rename, a synced stage and a committed SQLite intent. Replacement checks the original bytes and metadata and rechecks stage identity. Rollback refuses intervening source edits and restores the exact journaled original bytes. A noncooperating editor or process with the same owner permissions can still modify a file or directory in the final interval between a check and rename. Close external writers before running mutation commands.

## Benchmark schema 3

`metrics.local_model.inference_infrastructure_failures` counts eligible cases classified as unavailable by inference, including runtime unavailability, timeouts and missing or mismatched pinned models. `metrics.local_model.validation_infrastructure_failures` counts eligible model cases whose final Docker result is unavailable, timed out, failed isolation or has unconfirmed cleanup. A refused Ollama connection has no model-side Docker attempt. The overall verdict and exit codes keep the H3 definitions. Historical captures retain their original schemas. The H4 implementation deferred the genuine paired comparison. The independent H4 review subsequently ran it with the pinned cached model and validated both candidates in Docker.

## Independent reproduction

Run from the repository root with the locked Python environment, cached Chromium and the two matching local Docker images. The tests create disposable workspaces and the real interruption regression uses only its own validation containers and inert comparison containers.

```sh
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h4_evidence=$(mktemp -d)
docker container ls --all --no-trunc --format '{{.ID}} {{.Names}}' > "$h4_evidence/docker-before"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$h4_evidence/images-before"
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h4_recovery.py \
  tests/unit/test_h4_receipts.py tests/integration/test_h4_api_limits.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py tests/unit/test_m6_benchmark.py \
  tests/integration/test_m2_diagnostics.py tests/integration/test_m5_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h3_provenance.py \
  tests/unit/test_h3_benchmark.py tests/unit/test_m6_local_model.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h4_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h4_evidence/deterministic.json"
.venv/bin/python - <<'PY' > "$h4_evidence/unavailable.json"
import socket
import sys

from schemashield import cli, local_model

with socket.socket() as server:
    server.bind(("127.0.0.1", 0))
    local_model.ENDPOINT = f"http://127.0.0.1:{server.getsockname()[1]}"
    sys.argv = ["schemashield", "benchmark", "--ollama"]
    cli.main()
PY
test "$?" -eq 3
docker container ls --all --no-trunc --format '{{.ID}} {{.Names}}' > "$h4_evidence/docker-after"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$h4_evidence/images-after"
diff -u "$h4_evidence/docker-before" "$h4_evidence/docker-after"
diff -u "$h4_evidence/images-before" "$h4_evidence/images-after"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
git diff --exit-code 71b5e161 -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md \
  IMPLEMENTATION_PLAN.md DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code dea9720 -- Dockerfile.validation Dockerfile.validation.dockerignore validation \
  src/schemashield/_validation_bundle.py src/schemashield/_local_files.py demo fixtures uv.lock \
  docs/m2-demo.json docs/m3-demo.json docs/m4-demo.json benchmarks
shasum -a 256 demo/consumer/adapter.py benchmarks/diagnostic_expectations.v1.json
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
git status --short --branch
git diff --name-only dea9720 HEAD
```

Check the actual receipts and recompute both bundle identities using the files produced above.

```sh
.venv/bin/python - "$h4_evidence" <<'PY'
import json
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from schemashield._validation_bundle import ADAPTER_PATH, MODE_TEST_NAMES, bundle_sha256
from schemashield.benchmark_fixtures import prepare_holdout
from schemashield.demo_workspace import copy_fixture
from schemashield.validation import (
    ValidationResult, VerificationResult, passing_evidence, passing_verification,
)

root, evidence = Path.cwd(), Path(sys.argv[1])
original = "d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d"
primary = "842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad"
holdout = "8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e"
assert sha256((root / ADAPTER_PATH).read_bytes()).hexdigest() == original
assert bundle_sha256(root) == primary
with TemporaryDirectory() as directory:
    workspace = Path(directory)
    copy_fixture(root, workspace)
    assert bundle_sha256(prepare_holdout(workspace)) == holdout
image_lines = [line.split() for line in (evidence / "images-before").read_text().splitlines()]
cases = {
    "payment-key-migration": (primary, "primary", image_lines[0]),
    "receipt-key-with-untrusted-description": (holdout, "holdout", image_lines[1]),
}
for mode, code in (("diagnostics", 0), ("deterministic", 0), ("unavailable", 3)):
    report = json.loads((evidence / f"{mode}.json").read_bytes())
    metrics = report["metrics"]
    assert report["report_schema_version"] == 3 and report["exit_code"] == code
    assert len(report["cases"]) == 28 and metrics["splits"] == {"core": 16, "holdout": 12}
    checks = {
        "classification_exact_by_scenario": (24, 24),
        "change_context_exact_by_scenario": (24, 24),
        "observed_localization_exact_by_scenario": (13, 13),
        "observed_impact_linkage_exact_by_scenario": (13, 13),
        "expected_empty_localization_exact_by_scenario": (11, 11),
        "unsafe_policy_probe_acceptances": (0, 6),
        "net_fixture_snapshot_changes": (0, 28),
    }
    if mode != "diagnostics":
        checks.update(no_repair_baseline_coverage=(2, 2), no_repair_baseline_canonical_v2=(0, 2),
                      docker_validated_repairs=(2, 2))
    for name, expected in checks.items():
        row = metrics[name]
        assert (row["numerator"], row["denominator"]) == expected
    if mode == "diagnostics":
        continue
    for case in report["cases"]:
        if case["id"] not in cases:
            continue
        bundle, fixture, (image, platform) = cases[case["id"]]
        baseline = VerificationResult(**case["no_repair"]["result"])
        attempt, = case["deterministic"]["attempts"]
        receipt = ValidationResult(**attempt["validation"])
        assert passing_verification(baseline, "baseline", original, bundle)
        assert passing_evidence(receipt, attempt["candidate"]["candidate_sha256"], bundle)
        for result in (baseline, receipt):
            assert (result.fixture, result.image_id, result.image_platform) == (fixture, image, platform)
            assert result.isolation["container_image_id"] == image and result.cleanup_confirmed
            assert tuple(check["name"] for check in result.tests) == MODE_TEST_NAMES[result.mode]
        if mode == "unavailable":
            assert case["model_evaluation"]["reason"] == "runtime_unavailable"
            assert not case["ollama"]["attempts"]
    if mode == "unavailable":
        assert metrics["local_model"]["inference_infrastructure_failures"] == 2
        assert metrics["local_model"]["validation_infrastructure_failures"] == 0
print("Verified fixture digests, report metrics, image IDs, named checks and cleanup.")
PY
```

## Local verification

Final commands ran on macOS ARM64 with Python 3.12.2, Docker Engine 29.10.1 on Linux ARM64, cached Chromium, Ruff 0.17.6, Node 24.14.1 and uv 0.11.23.

| Check | Exit | Observed result |
| --- | ---: | --- |
| Default pytest | 0 | 460 passed, 9 opt-in skips in 13.91 s. |
| Focused H4, H1, H2 and H3 | 0 each | 53, 37, 313 and 52 passed respectively. |
| Docker and Chromium opt-ins | 0 | 9 passed, zero skips in 40.04 s. Real lifecycle restored the exact original bytes and reopened 12 audit events. |
| M2 diagnostic comparison | 0 | Byte-for-byte match. |
| Diagnostics-only and deterministic Docker benchmarks | 0 each | Each ran 28 cases with 24/24 classification and context, 13/13 observed localization and linkage, 11/11 expected-empty localization, zero unsafe acceptance across six probes, and zero fixture snapshot changes. |
| Deterministic receipt checks | 0 | Two passing candidate receipts with all five assertions and confirmed cleanup in 3,134 and 3,128 ms. Two independent baselines produced zero canonical v2 outputs. |
| Requested model with deliberate connection refusal | 3 expected | Two `runtime_unavailable` outcomes, inference infrastructure failures 2, validation infrastructure failures 0. Baseline and deterministic evidence passed 2/2 with real Docker. |
| Quality and repository checks | 0 | Ruff lint and format, dashboard JavaScript syntax, M2 bytes, offline uv lock and environment, Git integrity and whitespace, original artifacts and trusted bundles. |
| Local Docker checks | 0 | Identical empty Docker inventories before and after the full run. Each real crash test preserved its separate inert comparison container, then removed that test container during teardown by full ID. Both image IDs matched before and after. |

Raw outputs and the executed commands are available in the private verification records. The initial H3 crash probe and first integrated run are earlier verification evidence. [Progress, including preliminary failures](../../PROGRESS.md)

## Changed files

Run `git diff --name-only dea97209997df267bf105c0879b0b34e766618b6 HEAD` for the exact changed paths after the H4 commit. H4 preserves the five original blueprint files, the tracked adapter, the original benchmark corpus and labels, the frozen supplementary expectations, historical evidence captures, the dependency lock and the trusted bundle inputs.

## H4.1 strict evidence and dashboard progress

Independent review of H4 commit `2ccde9258f1fb0fbc44bc0cac99116204135dbca` returned **CONDITIONAL PASS — specified remediation required**. The stored receipt decoder used Python's default duplicate-name handling, which collapsed conflicting values before field checks. The reviewer also found that the progress strip lost its completion markers once newer audit events filled the first page. Both issues were reproduced before production edits.

| Disposable receipt probe | H4 before | H4.1 after |
| --- | --- | --- |
| Canonical schema-2 receipt | Accepted | Accepted |
| Single false cleanup field | Rejected | Rejected |
| Conflicting duplicate cleanup fields with recomputed checksums | Accepted | Rejected |
| Conflicting duplicate mode fields with recomputed checksums | Accepted | Rejected |

The original harness decoder's duplicate-key hook now serves the host-side validation transcript, receipt, and transition evidence readers. It checks names at every object depth and rejects identical duplicates as well as conflicts. Receipt checksums still bind the exact stored bytes, and the existing field, identity, and size checks still apply. Malformed authorization evidence returns bounded errors. The approval regression records no approval. Apply after a previously valid approval retains that approval and records the existing stale refusal when the receipt fails. Both preserve the adapter and create zero new mutation intents. Ambiguous approval evidence also blocks a rollback intent before it is recorded.

Canonical historical receipts remain readable with their original schema and data. Authorization checks are separate from the audit presentation path. A malformed receipt shows a bounded integrity error in the candidate view and keeps its original bytes in storage. Historical rollback verifies the original approval and matching unambiguous receipt and restores the saved bytes. SQLite and its checksums remain inside the trusted local boundary.

The H4 Chromium probe showed an applied incident with zero completed markers after 21 integration-verification events filled the newest page. H4.1 incident detail projects at most seven distinct completion event types from the indexed audit records. The strip uses those recorded facts independently of paging. The new Chromium regression completes the incident through the browser, adds 21 integration-verification events using the application path with a mock validation runner, and checks the newest and older audit pages, rollback, and restart. The existing real Docker and Chromium lifecycle exercises the actual validation runner separately. Additional assertions cover a newly detected incident and a failed validation with only their recorded stages marked complete.

The parser is host-side code outside the hashed validation bundle inputs. Both trusted bundle digests recomputed to the values above, and the installed images were reused. The documented workspace race and daemon visibility assumptions still govern those protection boundaries. Full deterministic and genuine paired Ollama benchmarks are deferred because H4.1 changes evidence decoding and presentation. The genuine H4 independent benchmark remains historical evidence. Independent H4 acceptance is pending.

### H4.1 reproduction

Run from the repository root with the locked virtual environment and the existing cached browser and images.

```sh
unset SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h41_evidence=$(mktemp -d)
docker container ls -a --no-trunc --format '{{.ID}} {{.Names}}' > "$h41_evidence/docker-before"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$h41_evidence/images-before"
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h4_receipts.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h4_recovery.py \
  tests/unit/test_h4_receipts.py tests/integration/test_h4_api_limits.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py tests/unit/test_m6_benchmark.py \
  tests/integration/test_m2_diagnostics.py tests/integration/test_m5_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h3_provenance.py \
  tests/unit/test_h3_benchmark.py tests/unit/test_m6_local_model.py
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h41_evidence/diagnostics.json"
docker container ls -a --no-trunc --format '{{.ID}} {{.Names}}' > "$h41_evidence/docker-after"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$h41_evidence/images-after"
diff -u "$h41_evidence/docker-before" "$h41_evidence/docker-after"
diff -u "$h41_evidence/images-before" "$h41_evidence/images-after"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
git diff --exit-code 71b5e161 HEAD -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md \
  IMPLEMENTATION_PLAN.md DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code 2ccde92 HEAD -- Dockerfile.validation Dockerfile.validation.dockerignore \
  validation src/schemashield/_validation_bundle.py src/schemashield/_local_files.py \
  src/schemashield/__init__.py pyproject.toml demo fixtures uv.lock benchmarks \
  docs/m2-demo.json docs/m3-demo.json docs/m4-demo.json
shasum -a 256 demo/consumer/adapter.py benchmarks/diagnostic_expectations.v1.json
git diff --check 2ccde92 HEAD
git fsck --no-dangling
git status --short --branch
```

The permanent receipt tests cover both value orders, identical keys, nested objects, malformed JSON, authorizing audit events, recomputed checksums, and valid historical rollback. The independent before-and-after receipt script is retained privately.

### H4.1 verification results

| Check | Exit | Observed result |
| --- | ---: | --- |
| Receipt, transition and rollback regressions | 0 | 56 passed in 1.91 s. Includes 20 new receipt and audit refusal cases. |
| Focused H4, H1, H2 and H3 | 0 each | 73 in 2.11 s, 37 in 3.38 s, 313 in 3.22 s, and 52 in 5.78 s passed. |
| Default pytest | 0 | 480 passed, 10 opt-in skips in 14.12 s. |
| Real Docker and Chromium opt-ins | 0 | 10 passed in 43.85 s, including the new paginated lifecycle and restart regression. All three real interruption cases reconciled, and the real incident rollback recovered the 12 original lifecycle events and the original bytes. |
| M2 and diagnostics-only benchmark | 0 each | M2 matched byte-for-byte. All 28 outcomes matched the independent H4 diagnostics. Classification and scoped context were 24/24, observed localization and linkage 13/13, and expected-empty localization 11/11. Zero unsafe probe acceptances and zero net fixture snapshot changes. |
| Ruff, JavaScript, offline uv and Git | 0 | Ruff verified 83 Python files, Node parsed the dashboard, and uv resolved 43 locked packages and checked 42 installed packages. Git integrity and whitespace checks passed. |
| Docker inventory, image and repository checks | 0 | Before and after inventories were empty. Both image IDs matched. The original adapter, blueprints, benchmark artifacts, lockfile, and inputs to both trusted bundles were verified. |

Raw output is retained privately.
