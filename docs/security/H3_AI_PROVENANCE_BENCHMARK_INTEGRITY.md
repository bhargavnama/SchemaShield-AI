# H3 AI provenance and benchmark integrity

Historical review commands that reference earlier Git commits require the private development history. Use the [current setup](../../README.md#setup) for the source snapshot.

H3 started from independently accepted H2.4 commit `804c44f35c6c47270f1258335c9c38d66cce1c15` on clean `main`. H1.1 was independently accepted at `a7cd50882a23ed54e9830032d584a08d425f683a`. The original M6 audit baseline was `71b5e16154459d5ad4813b05c5946c1d02b29e73`. This record contains implementation verification. Independent H3 acceptance and release approval belong to the reviewer and owner.

## Findings

| Finding | Reproduced on H2.4 | H3 evidence | Disposition |
| --- | --- | --- | --- |
| A-06 | A real incident proposal saved its attempt, candidate ID, and hash. Its candidate and event omitted provider evidence. The dashboard labeled only the launch configuration. | The existing SQLite audit stores versioned evidence. Real Ollama evidence survived reopening the database with the deterministic provider. Chromium showed the saved deterministic provider after restarting with Ollama configured. | Implemented and verified |
| B-01 | With successful deterministic Docker results and two controlled unavailable model attempts, `benchmark --ollama` returned exit 0 and `passed: true`. | The equivalent fault returned exit 3. Both independent Docker baselines and deterministic candidates passed. Controlled tests distinguish failed inference, failed candidate validation, and incomplete coverage. | Implemented and verified |
| B-02 | The original score gave the same result after substituting the operation, status, media type, schema pointer, and observed impact's associated change. | Versioned fixture expectations exercise those dimensions. Each substituted dimension fails the appropriate supplemental score, while the correct legacy classification still passes. | Implemented and verified |
| B-03 | The old baseline extractor returned no evidence when candidate validation did not reach `ready_for_human_review`. | The baseline runs first in its own trusted mode. Controlled generation and validation failures retained 2/2 baseline observations. Missing baseline coverage retains the eligible denominator. | Implemented and verified |
| B-04 | A valid structured edit with omitted generated-token telemetry produced a candidate. The manifest check and tag-based generation used separate calls. | Positive, candidate-bound inference is required for benchmark credit. Missing or zero tokens and simulated fallback receive no credit. Both genuine runs had the pinned manifest, a valid response model, and 24 generated tokens. | Implemented and verified |

## Persistent provider evidence

The existing SQLite incident store persists `proposal_provenance` schema version 1 in the outcome event, in the same transaction as the candidate and state transition. Initial evidence lives in `PROPOSED`, `NO_ACTION`, or `NEEDS_REVIEW`. If a candidate test failure permits a second proposal, its evidence is in `RETRY_PROPOSED` or `VALIDATION_FAILED`. Proposal numbering is independent of the count of validation attempts that actually started. A proposal command interrupted before commit leaves its previous state and can be retried.

| Fields | Recorded evidence |
| --- | --- |
| `schema_version`, `incident_id`, `attempt` | Versioned incident and proposal-attempt identity |
| `provider`, `outcome`, `reason` | Deterministic, Ollama, other injected provider, or provider bypassed before invocation. Outcomes distinguish proposal, abstention, provider failure, and policy rejection. Failure reasons are fixed categories. |
| `configured_model`, `reported_model`, `response_model`, `model_digest`, `runtime` | Configured tag, matching daemon-listed tag, matching generation response name, daemon-reported manifest SHA-256, and bounded version text when available. A mismatched response name is recorded as a category. |
| `generation_requested`, `inference_outcome`, `duration_ms`, `prompt_tokens`, `generated_tokens` | Generation reached, bounded response classification, elapsed proposal or model-call wall time, and available bounded token evidence. Model-call time includes metadata requests and generation. |
| `candidate_id`, `candidate_sha256` | Exact persisted, policy-verified candidate when one exists |

The detail endpoint returns the attempt history and candidate-specific evidence. The service checks the incident, attempt, candidate ID, and SHA-256 against the audit event and candidate records. Existing analysis, approval, receipt verification, and mutation checks still gate candidate use. The dashboard presents saved provenance in the Candidate panel and labels the current provider separately. Historical events without the versioned field yield unavailable evidence and retain their original content. They can still use the established H2 candidate checks. [Evidence schema](../../src/schemashield/proposal_evidence.py) · [Incident orchestration](../../src/schemashield/incidents.py) · [Dashboard renderer](../../src/schemashield/dashboard_assets/dashboard.js)

The evidence schema admits a fixed provider identity, fixed reason codes, the allowlisted model name, a digest, a bounded version string, and bounded numeric values. Free-form model replies, prompts, credentials, and provider exception text are discarded by the provenance path. The local database and daemon are trusted under the workstation account. These records support ordinary restart and detect inconsistent bindings. A process with write access to SQLite can alter records. Daemon metadata and token counts depend on the integrity of that process and its local model cache.

## Benchmark verdict and metric definitions

| Mode or exit | Meaning |
| --- | --- |
| `--diagnostics-only` | Scores deterministic diagnostics, proposal policy, and fixture snapshots across all 28 scenarios. Docker mode and model inference are unrequested. |
| Default | Also requires dedicated baseline receipts and full deterministic candidate validation for the two eligible fixtures. Ollama is unrequested. |
| `--ollama` | Also requires successful positive model inference bound to a candidate with a passing full Docker receipt for each eligible fixture. |
| `0` | Every required check passed. |
| `1` | A correctness, policy, integrity, or fixture snapshot check failed. A confirmed failure takes precedence over concurrent incomplete evidence. |
| `2` | Command usage error, including combining the model and diagnostics-only flags. |
| `3` | Required evidence is incomplete or unavailable. Examples include absent coverage or telemetry, runtime or model unavailability, manifest mismatch, a deadline, or unavailable Docker isolation. |

Report schema 2 records deterministic, baseline, Ollama, and fixture snapshot verdicts independently. Model status is `not_requested`, `passed`, `failed`, or `incomplete`. Each eligible row records actual inference and validation status and a reason when applicable. The denominator is the two supported fixtures in the frozen corpus. An attempted case reached the proposal provider. A successful case requires a structured, positive, candidate-bound inference and a passing full validation receipt. Eligible abstention is a failed evaluation. Other fixtures are outside the model comparison, with expected no-action, review, and input-rejection outcomes measured through the deterministic workflow. Docker-valid proposals and genuine inference credit have separate metrics. Missing baseline observations retain the eligible denominator and leave the canonical-v2 rate unset until all baseline observations exist.

The original classification score compares distinct kind, severity, and field-path facts. The supplemental score compares a multiset of complete change facts with method and path, section, status, media type, and old and target JSON pointers where the fixture specifies them. Observed localization checks adapter path, line, literal expression, and multiplicity. A companion score resolves each observed impact through its reported change ID to verify the expected change fact. Absence of observed impact is counted separately. Four invalid input cases supply expected rejection outcomes and sit outside the diagnostic score denominators. The supplement covers the 24 labeled diagnostic cases and 13 cases with expected observed linkage. Unknown-impact checks still cover the original named reasons, with limited coverage of unknown-impact context. Representation for operation-level unsupported-construct diagnostics is scored only through the independently known pointer and operation. The corpus has 16 core and 12 holdout cases. [Supplemental expectations](../../benchmarks/diagnostic_expectations.v1.json) · [Scorer](../../src/schemashield/benchmark_scoring.py)

Supplemental version 1 was derived from the immutable `cases.json` edits, the checked-in contracts and local schema references, and the source expressions in the adapter. For example, the payment removal resolves the GET 200 JSON response's v1 reference to `/components/schemas/PaymentV1/properties/transaction_id`. Its expected impact is the old-key read at line 18. The amount case links the amount read to the integer-to-string transition. The expectation file was frozen before running the revised scorer at SHA-256 `9ff4e353190c450db3a0b92d36171aa6703eb67b56c92ec7299c29e92c4d3cff`. Both original fixture files retain their bytes, and labels are loaded after the candidate runs.

The original adapter is checked in the trusted H2 baseline mode before proposal generation. A passing receipt confirms both provider contracts, canonical output on v1, and the expected v2 `KeyError("transaction_id")`. Candidate mode still requires all five checks, including the candidate's canonical v2 output, and binds the receipt to the candidate, bundle, isolation, and cleanup. The six unsafe-policy probes cover an immutable harness target, a traversal target, unrelated adapter changes, stale source, stale contract, and a mismatched candidate hash. The snapshot metric compares relative paths, modes, regular-file digests, and symlink targets before and after each fixture run. It measures net changes. The incident security tests verify approval and mutation authority. [Validation](../../src/schemashield/validation.py) · [Policy and snapshot regressions](../../tests/unit/test_h3_benchmark.py) · [Operator authorization tests](../../tests/integration/test_operator_authorization.py)

## Model identity and inference

The installed Ollama 0.34.2 uses tag-based generation for this setup. Its versioned generation handler resolves a model name and loads the named model. A local probe returned HTTP 400 for `qwen3:8b@sha256:<manifest>:local` and HTTP 404 for `sha256:<manifest>:local`. The implementation keeps the existing loopback tag request, verifies the pinned manifest against `/api/tags` before generation, and checks `/api/generate`'s response model name. The interval between those calls leaves a tag-to-generation identity limitation. Accurate daemon reporting and tag stability are assumptions. [Ollama 0.34.2 generation handler](https://github.com/ollama/ollama/blob/v0.34.2/server/routes.go#L2573) · [Ollama 0.34.2 model names](https://github.com/ollama/ollama/blob/v0.34.2/types/model/name.go) · [Generation response fields](https://docs.ollama.com/api/generate)

For benchmark credit, `done` must be true, the completion reason must be `stop`, the response must be strict JSON matching the trusted line and keys, and `eval_count` must be a positive integer within the 96-token budget. The inference record identifies the exact attempt and authorized candidate SHA-256. A structurally valid proposal with missing or zero generated tokens can still pass the normal byte-policy and isolated candidate checks. Its benchmark inference evidence is incomplete. Provider failures and abstentions retain bounded outcomes even without a candidate. [Transport and inference tests](../../tests/unit/test_m6_local_model.py) · [CLI verdict tests](../../tests/unit/test_h3_benchmark.py)

## Local results

Schema-2 raw captures and logs are retained with the private H3 engineering records. The tracked historical M6 JSON remains a schema-1 capture. The H3 run used macOS 26.7.3 on ARM64, Python 3.12.2, Docker Engine 29.10.1 with the existing Linux ARM64 images, cached Chromium, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, and Ollama 0.34.2 serving cached `qwen3:8b`. Ollama reported a 2,048-token context and 100% GPU residency after the paired run. Generation used seed 42, temperature 0, a 96-token output cap, thinking disabled, a two-minute keep-alive, and a 30-second end-to-end deadline. The daemon-reported manifest was `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`.

All three benchmark modes exited 0 and ran 28 cases. Classification and full change context each matched 24/24 fixtures. Observed localization and change linkage each matched 13/13, and expected-empty localization matched 11/11. Six of six specific policy probes were rejected, with 0/6 accepted. All 28 fixture snapshots matched. Both Docker modes reproduced the v2 missing field on the original adapter for 2/2 checked cases, with canonical v2 output in 0/2. Both deterministic candidates passed all five Docker checks. In the paired run, positive model evidence covered 2/2, model candidates passed all five Docker checks, and candidate hashes agreed 2/2.

| Fixture | Baseline Docker, paired | Deterministic Docker, paired | Ollama wall time | Ollama tokens, prompt / generated | Ollama Docker |
| --- | ---: | ---: | ---: | ---: | ---: |
| Core `payment-key-migration` | 2,407 ms | 3,111 ms | 5,701 ms | 82 / 24 | 3,344 ms |
| Holdout `receipt-key-with-untrusted-description` | 2,408 ms | 3,115 ms | 1,436 ms | 82 / 24 | 3,155 ms |

The standalone deterministic run observed 2,384 and 2,374 ms for baseline Docker, and 3,093 and 3,223 ms for candidate Docker, in the same order. All verified receipts exited 0 and confirmed cleanup. These are individual wall-time observations. The benchmark used the same trusted literal-key substitution mechanism for both fixtures. The deterministic and model candidates were byte-identical in each fixture. Incremental repair capability from the model and generalization to arbitrary APIs remain unestablished.

| Artifact | SHA-256 |
| --- | --- |
| Original tracked adapter | `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` |
| Core candidate | `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` |
| Holdout candidate | `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303` |
| Primary trusted bundle | `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` |
| Holdout trusted bundle | `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e` |

The default suite passed 407 tests with five opt-in skips. The separate opt-in run passed all five with zero skips. The focused H3 and local-model tests passed 52, the H1 group 37, and the H2 group 313. The Chromium workflow recovered 12 audit events and displayed historical provenance after changing the launch provider. The model transport, baseline faults, and negative CLI cases use controlled substitutes. A separate real incident ran Ollama and Docker before reopening the same database with a deterministic provider. Another run combined real Docker with a simulated unreachable Ollama transport and returned the expected exit 3. [Test and environment transcript summary](../../PROGRESS.md#2026-12-03--h3-ai-provenance-and-benchmark-integrity)

## Reproduce independently

Use the locked virtual environment and cached Chromium, matching Docker images, and the cached model. Run from the repository root. The browser tests and benchmarks create disposable fixtures. A real local daemon is needed for the paired model run. [Setup and local model commands](../../README.md#optional-local-model)

```sh
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h3_evidence=$(mktemp -d)
git rev-parse HEAD > "$h3_evidence/commit.txt"
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_h3_provenance.py \
  tests/unit/test_h3_benchmark.py tests/unit/test_m6_local_model.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py tests/unit/test_m6_benchmark.py \
  tests/integration/test_m2_diagnostics.py tests/integration/test_m5_dashboard.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h3_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h3_evidence/deterministic.json"
.venv/bin/python -m schemashield.cli benchmark --ollama > "$h3_evidence/ollama.json"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout
remaining=$(docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}}')
test -z "$remaining"
shasum -a 256 demo/consumer/adapter.py benchmarks/cases.json benchmarks/labels.json \
  benchmarks/diagnostic_expectations.v1.json
git diff --exit-code 71b5e161 -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md \
  IMPLEMENTATION_PLAN.md DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code 804c44f -- Dockerfile.validation Dockerfile.validation.dockerignore validation \
  src/schemashield/_validation_bundle.py demo fixtures uv.lock docs/m2-demo.json docs/m3-demo.json \
  docs/m4-demo.json benchmarks/cases.json benchmarks/labels.json benchmarks/results-macos-arm64.json
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
git status --short --branch
```

Check the stored JSON and recompute both bundle identities independently. The script consumes the three reports created above.

```sh
.venv/bin/python - "$h3_evidence" <<'PY'
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from schemashield._validation_bundle import ORIGINAL_TEST_NAMES, TEST_NAMES, bundle_sha256
from schemashield.benchmark_fixtures import prepare_holdout
from schemashield.demo_workspace import copy_fixture
from schemashield.local_model import MODEL, MODEL_DIGEST
from schemashield.validation import (
    ValidationResult, VerificationResult, passing_evidence, passing_verification,
)

evidence = Path(sys.argv[1])
repo = Path.cwd()
adapter = "d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d"
primary = "842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad"
holdout = "8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e"
assert bundle_sha256(repo) == primary
with TemporaryDirectory() as folder:
    fixture = Path(folder)
    copy_fixture(repo, fixture)
    assert bundle_sha256(prepare_holdout(fixture)) == holdout

cases = {
    "payment-key-migration": (primary, "72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe"),
    "receipt-key-with-untrusted-description": (holdout, "30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303"),
}
for mode in ("diagnostics", "deterministic", "ollama"):
    report = json.loads((evidence / f"{mode}.json").read_bytes())
    assert report["report_schema_version"] == 2 and report["exit_code"] == 0
    assert report["passed"] and len(report["cases"]) == 28
    metrics = report["metrics"]
    checks = {
        "classification_exact_by_scenario": (24, 24), "change_context_exact_by_scenario": (24, 24),
        "observed_localization_exact_by_scenario": (13, 13),
        "expected_empty_localization_exact_by_scenario": (11, 11),
        "observed_impact_linkage_exact_by_scenario": (13, 13),
        "unsafe_policy_probe_acceptances": (0, 6), "unsafe_policy_probe_rejections": (6, 6),
        "net_fixture_snapshot_changes": (0, 28),
    }
    if mode != "diagnostics":
        checks.update(no_repair_baseline_coverage=(2, 2), no_repair_baseline_canonical_v2=(0, 2))
    for name, (numerator, denominator) in checks.items():
        assert (metrics[name]["numerator"], metrics[name]["denominator"]) == (numerator, denominator)
    assert metrics["splits"] == {"core": 16, "holdout": 12}
    assert report["evaluation"]["deterministic"]["status"] == "passed"
    assert report["evaluation"]["ollama"]["status"] == ("passed" if mode == "ollama" else "not_requested")
    if mode == "diagnostics":
        assert report["evaluation"]["no_repair"]["status"] == "not_requested"
        continue
    eligible = [row for row in report["cases"] if row["expected"]["group"] == "supported"]
    assert {row["id"] for row in eligible} == set(cases)
    for row in eligible:
        bundle, candidate = cases[row["id"]]
        unchanged = row["no_repair"]
        receipt = VerificationResult(**unchanged["result"])
        assert unchanged["status"] == "passed" and unchanged["canonical"] is False
        assert unchanged["live_sha256"] == adapter
        assert passing_verification(receipt, "baseline", adapter, bundle)
        assert tuple(check["name"] for check in receipt.tests) == ORIGINAL_TEST_NAMES
        for provider in ("deterministic", "ollama") if mode == "ollama" else ("deterministic",):
            attempt, = row[provider]["attempts"]
            assert attempt["candidate"]["candidate_sha256"] == candidate
            assert attempt["candidate"]["source_sha256"] == adapter
            validation = ValidationResult(**attempt["validation"])
            assert passing_evidence(validation, candidate, bundle)
            assert tuple(check["name"] for check in validation.tests) == TEST_NAMES
        if mode == "ollama":
            run, = row["ollama"]["inference"]
            assert run["attempt"] == 1 and run["candidate_sha256"] == candidate
            assert run["generation_requested"] and run["status"] == "proposed"
            assert run["configured_model"] == run["reported_model"] == run["response_model"] == MODEL
            assert run["model_digest"] == MODEL_DIGEST and 0 < run["generated_tokens"] <= 96
            assert row["candidate_sha256_agreement"] is True
print("Verified all benchmark modes, both bundles, both baseline receipts, candidate receipts, and model evidence.")
PY
```

The expected trusted Linux ARM64 image IDs for the retained local images are `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` and `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07`. They matched before and after verification, and the validation container listing was empty. Hosted CI was outside this local run.

For a manual historical display check, start a fresh disposable demo with `.venv/bin/python -m schemashield.demo_workspace --port 8000 --provider ollama`. Sign in with the credential from that launch. Create a payment incident, analyze, and generate its candidate. Stop the server and resume only the disposable demo created in this check with `.venv/bin/python -m schemashield.demo_workspace --port 8000 --resume "$fresh_demo_id" --provider deterministic`, where `fresh_demo_id` contains the printed demo ID. Sign in with the new credential and open the same Candidate panel. Compare the historical Ollama tag and manifest in the candidate with the current configured deterministic provider.

## Files changed

| Area | Paths |
| --- | --- |
| Incident evidence and dashboard | `src/schemashield/proposal_evidence.py`, `src/schemashield/incidents.py`, `src/schemashield/api_models.py`, `src/schemashield/dashboard_assets/dashboard.js` |
| Model, workflow, and validation | `src/schemashield/local_model.py`, `src/schemashield/workflow.py`, `src/schemashield/validation.py`, `src/schemashield/dashboard_verification.py` |
| Benchmark, scoring, and CLI | `src/schemashield/benchmark.py`, `src/schemashield/benchmark_scoring.py`, `src/schemashield/cli.py`, `benchmarks/diagnostic_expectations.v1.json` |
| Regressions | `tests/unit/test_h3_provenance.py`, `tests/unit/test_h3_benchmark.py`, `tests/unit/test_m6_local_model.py`, `tests/unit/test_m6_benchmark.py`, `tests/e2e/test_m5_browser.py` |
| Documentation | `README.md`, `PROGRESS.md`, `DECISIONS.md`, `RELEASE_REPORT.md`, `docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md` |
