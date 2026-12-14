# SchemaShield

SchemaShield is a local demonstration of how to diagnose and repair a breaking API change. In its synthetic payments integration, provider v2 renames `transaction_id` to `payment_id`. Both provider versions conform to their own OpenAPI contracts, but the old consumer raises `KeyError` because it still reads the original key.

SchemaShield compares the contracts, locates the affected Python expression using the AST, and uses a trusted migration hint to propose one literal-key replacement. The default provider constructs the edit deterministically. An optional local Ollama provider runs Qwen3 8B inference to propose the same bounded edit. An independent policy gate checks the exact candidate, and a fixed test harness in restricted Docker checks that it preserves the consumer's canonical output. The dashboard shows the diff and evidence so the operator can approve that exact candidate, apply it separately, verify the result, and roll it back.

[Quick start](#setup) · [Portfolio demonstration](docs/release/H5_RELEASE_READINESS.md#portfolio-demonstration) · [Evaluation](#verified-evaluation) · [Release evidence](RELEASE_REPORT.md)

## Architecture

```mermaid
flowchart LR
    C[Versioned OpenAPI contracts] --> D[Compare and locate AST impact]
    D --> P[Trusted hint and proposal provider]
    P --> G[Candidate policy]
    G --> V[Docker checks and versioned receipt]
    V --> A[Operator approval]
    A --> M[Explicit apply and verify]
    M --> R[Rollback]
    V --> S[(SQLite incidents and audit)]
    M --> S
    R --> S
```

Python, FastAPI and Pydantic serve a loopback API and a static HTML, CSS, and vanilla JavaScript dashboard. SQLite keeps the incident, approval, and mutation journal. Docker runs the fixed validation harness. uv locks Python dependencies, pytest and Playwright exercise the workflow, and Ruff checks Python style. See the [design blueprint](ARCHITECTURE.md), [implementation milestones](IMPLEMENTATION_PLAN.md), and [current trust model](#security-and-current-limitations).

## Setup

The supported distribution is a source checkout with a locked editable install through `uv sync`. The commands use tracked fixtures and assets from the checkout. Release verification used CPython 3.12.16 and uv 0.13.15 on macOS ARM64 locally and on Ubuntu 24.04 AMD64 in H5.4.3 hosted CI. The package also declares Python 3.11 compatibility. The release checks used Python 3.12 exclusively. Wheel-only installation, containers shipped as products, and installers are outside the current distribution scope. [Historical release evidence](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)

Install CPython 3.12.16 and put it on `PATH`. Obtain the uv 0.13.15 `uv-aarch64-apple-darwin.tar.gz` archive from Astral’s official release using a maintained HTTPS client. Before extracting it, run `shasum -a 256 uv-aarch64-apple-darwin.tar.gz` and compare with `fd5de59c5e2bb987ee79ecfc4176973a0ad0befa8a8833e2dbf09a17678a6c21`. Put the extracted `uv` on `PATH` and check `uv --version`. Docker Desktop is needed for baseline, validation, and live verification. The local H5.4.1 rerun used existing Docker Desktop 4.101.0 for isolated validation and a separate BuildKit 0.35.2 builder for image builds. Node.js is used for the optional dashboard syntax check. Playwright is used for browser tests. [Astral release](https://github.com/astral-sh/uv/releases/tag/0.13.15) · [CPython release](https://www.python.org/downloads/release/python-31216/)

```sh
uv sync --locked --extra dev --python 3.12.16 --no-python-downloads --no-cache
source .venv/bin/activate
python --version
```

The first setup may fetch locked packages from PyPI. To open the dashboard, [build the primary validation image](#validate-the-deterministic-repair-in-docker) once from the pristine checkout, then [launch the disposable demo](#open-the-dashboard-in-a-disposable-workspace). Use [the test commands](#automated-verification) to check the checkout without a dashboard session.

## Verify the broken integration

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m pytest -v tests/integration/test_payment_integration.py
```

Both provider versions serve `GET /payments/demo-001`. The v1 body has `transaction_id` and the consumer returns the canonical record `{"transaction_id":"demo-001","amount":100}`. The v2 body has `payment_id` and conforms to its own contract. The consumer raises `KeyError("transaction_id")` on that response. The test asserts the error, so the expected break produces a passing test.

The tests run the actual FastAPI applications through HTTPX's in-process ASGI transport. They compare each provider's `/openapi.json` with the checked-in OpenAPI 3.0.3 contract and validate the served payment response against that contract.

## Compare the contracts and locate the affected code

Run from the repository root with `.venv` activated.

```sh
python -m schemashield.cli analyze payment-id-rename
```

The JSON includes each contract's version and SHA-256, structural changes with stable IDs and pointers, and separate AST findings linked by change ID. The required `transaction_id` field was removed from the `200 application/json` response for `GET /payments/demo-001`. The AST finds `payload["transaction_id"]` at `demo/consumer/adapter.py:18`. The added `payment_id` field is a separate finding. It is potentially breaking because the old response schema rejected extra properties. The report marks the scenario for review.

Compare a fresh run with the [captured diagnostic JSON](docs/m2-demo.json) and verify the locked installation.

```sh
set -o pipefail
python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --python 3.12 --no-python-downloads --no-cache
```

Include `--extra browser` in the sync check if you installed the browser test extra.

### Diagnostic scope

- The loader validates the supported subset of UTF-8 OpenAPI 3.0 JSON, capped at 1 MiB per input. It resolves same-document JSON Pointers in OpenAPI reference-bearing slots and treats example values and schema property names as data. It rejects external references, wrong-kind or missing targets, reference siblings, cycles, and over-limit graphs. Operation tags must be an array of strings and deprecation must be boolean. The loader checks recognized documentation and Example Object metadata, including resolved local examples. URL fields are checked as strings.
- The comparator handles concrete paths and HTTP statuses, concrete media types, request required fields, nested typed objects, scalar types, and boolean `additionalProperties`. Arrays, composition, validation constraints, parameter or security semantics, response fallbacks, and media ranges produce `unknown` findings where encountered. Contract-level findings require review across the document. Unconstrained integer-to-number widens a request and breaks a response. Number-to-integer has the opposite compatibility. Unsupported primitive constraints yield unknown evidence.
- AST analysis reads only the registered adapter. Repair requires an eligible path to one literal subscript, a supported client-to-`.json()` binding, and one declared response status and media type. Continuation depends on both the statement form and the expressions it evaluates. Unmodeled arithmetic, arbitrary calls, complex targets, mutations, and loops leave later matches as `unknown` even after fresh response bindings. A proved exit stops the scan. Observed evidence uses expected HTTP and JSON semantics under normal completion. [Supported repair grammar](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h23-supported-grammar)

## Validate the deterministic repair in Docker

On Apple Silicon, start Docker Desktop and select a builder with BuildKit 0.35.2 or newer. The commands below assume the Desktop builder meets that floor. Set `SCHEMASHIELD_BUILDER` to the name of a reviewed local builder if needed. Check the BuildKit version printed by `inspect` before building. [Docker security fixes](https://docs.docker.com/engine/release-notes/29/#29102)

```sh
source .venv/bin/activate
docker --context desktop-linux version --format '{{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}'
docker --context desktop-linux buildx inspect "${SCHEMASHIELD_BUILDER:-desktop-linux}"
docker --context desktop-linux buildx build --builder "${SCHEMASHIELD_BUILDER:-desktop-linux}" --load --platform linux/arm64 --file Dockerfile.validation --tag schemashield-validation:m3 .
shasum -a 256 demo/consumer/adapter.py
python -m schemashield.cli repair payment-id-rename
shasum -a 256 demo/consumer/adapter.py
SCHEMASHIELD_REAL_DOCKER=1 python -m pytest -q tests/e2e/test_m3_docker.py
```

The build uses public digest-pinned images and installs the existing uv lock. Build the image again after changing a trusted bundle file, including the harness, provider fixtures, or lockfile. Execution uses the local image and a network-disabled container. On macOS the runner uses Docker Desktop's local Unix socket at `~/.docker/run/docker.sock`. It checks `PATH` and then `~/.docker/bin/docker` for the executable.

The CLI checks a trusted fixture that binds both contract hashes to the key migration, shows the exact diff and policy decision, and returns `ready_for_human_review` after validation. The fixed harness verifies both provider contracts, canonical v1 output, the original v2 `KeyError("transaction_id")`, and the candidate's canonical v2 output `{"transaction_id":"demo-001","amount":100}`. The two live adapter hashes match. See the [historical M3 Docker run](docs/m3-demo.json) and [H2 harness protocol](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#verification-modes-and-receipts).

The runner verifies Docker's effective settings before start and checks key controls inside the container. It uses UID/GID 65532, `--network=none`, read-only root and candidate file, a 16 MiB `/tmp` tmpfs, dropped capabilities, no new privileges, one CPU, 256 MiB memory with zero additional swap, and 64 processes. The provider and test bundle live in the read-only image. The runner allows 60 seconds per validation including cleanup, captures at most 64 KiB, and removes its disposable container. A missing daemon, stale bundle, or isolation mismatch fails closed.

The two Docker pytest cases require the explicit environment flag above. They exercise a real successful validation and a real stale-bundle rejection. Ordinary unit tests also cover mocked Docker errors, timeout and cleanup, and the attempt limit. The default provider produces one deterministic candidate. An eligible candidate test failure can permit a second attempt when the provider has another proposal.

## Open the dashboard in a disposable workspace

From the repository root with Docker Desktop running:

```sh
source .venv/bin/activate
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' schemashield-validation:m3
python -m schemashield.demo_workspace --port 8000
```

The launcher prints a demo ID, the dashboard URL, and the path to a private operator credential file. It copies the fixed fixtures into a new private `.schemashield/demos/<demo-id>/` directory. All browser actions target that copy, which has its own incident database. The tracked provider and consumer files stay available for normal tests and image builds.

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Read the credential from the printed file in a private local terminal or editor, paste it into **Operator credential**, and select **Sign in**. Use it only in that field or the authenticated API flow below. The launcher prints the file path and removes the file and its private directory on graceful shutdown with Ctrl+C or `SIGTERM`. An uncatchable stop such as `SIGKILL` can leave the private file on disk. Reloading the dashboard clears the page's session proof, so sign in again with the same launch credential. A server restart creates a new credential and invalidates previous sessions.

1. Select **Check baseline** to verify both provider contracts and run the original adapter inside Docker. This check works independently of the proposal provider, including when the configured Ollama endpoint is unavailable. Confirm canonical v1 output and the expected v2 missing-field error. Expand **Check evidence** for the actual output.
2. Select `payment-id-rename` and **Create incident**. Select **Analyze drift**. In **Contracts**, compare both contract versions and hashes. In **AST impact**, find `payload["transaction_id"]` at `demo/consumer/adapter.py:18`.
3. Select **Generate candidate**, then **Run Docker validation**. Open **Candidate** to review the historical provider, trusted hint hash, exact replacement, and diff. Open **Validation** for actual test output, exit code, duration, isolation, and cleanup.
4. Select **Approve candidate**, review the dialog's candidate hash and incident version, and confirm. Observe that the state remains **Awaiting approval** and that approval is now recorded. Select **Apply approved candidate** and confirm separately.
5. Select **Verify integration**. In **Application**, inspect the isolated checks for the bytes read from the applied adapter. The v2 result should show the canonical `{"transaction_id":"demo-001","amount":100}` and the recorded live hash.
6. Inspect the sequential **Audit** events. Select **Roll back** and confirm. Compare the rollback after hash with the apply before hash. Use **Verify integration** once more to see the restored v1 behavior and the expected v2 failure.
7. Stop the server with Ctrl+C. To verify persistence, reopen the same demo using its printed ID, sign in with the new credential, and inspect the incident and audit timeline. The configured provider at the top describes this launch. Each candidate shows saved historical evidence or reports that it is unavailable for older records.

```sh
python -m schemashield.demo_workspace --port 8000 --resume demo-REPLACE_WITH_PRINTED_ID
```

For a fresh run, launch without `--resume`. Prior workspaces and their audit history stay on disk. After stopping the launcher, you can delete the single `.schemashield/demos/<printed-demo-id>/` directory if you no longer need its audit history and any pending validation cleanup has completed. If port 8000 is busy, pass an unused port with `--port`. If Docker checks fail, start Docker Desktop, check the image and bundle, and inspect the dashboard's evidence. Rebuild the image from the pristine checkout if the installed image is missing or stale. A terminated failed incident requires a new incident. If a request returns 409, review the refreshed version and evidence before deciding whether to act again.

Historical M5 Chromium captures show the dashboard layout before H1 operator sign-in. [Desktop review](docs/m5-desktop.png) · [Candidate and validation](docs/m5-validation.png) · [Mobile review](docs/m5-mobile.png) · [Audit after restart](docs/m5-audit.png)

## Run the local service

Start the disposable dashboard above. In a second terminal, check the public loopback endpoints. Press Ctrl+C in the first terminal to stop the service.

```sh
curl --noproxy '*' --fail --silent --show-error http://127.0.0.1:8000/health
curl --noproxy '*' --fail --silent --show-error http://127.0.0.1:8000/scenarios
```

`/health` returns `{"status":"ok"}`. `/scenarios` lists the `payment-id-rename` fixture. `GET /openapi.json` publishes route metadata. Launching `schemashield.api:app` directly with Uvicorn exposes public metadata and the dashboard shell with operator authentication disabled.

The launcher accepts the explicit `--direct-checkout` opt-in for development against the current checkout. In that mode, applying an approved repair replaces the tracked `demo/consumer/adapter.py`. Use the disposable launcher or lifecycle tests for demonstrations. Both launcher modes bind loopback, disable proxy-header trust, and require a launch credential for the incident API.

### Incident endpoints

`GET /session` starts a guest session. Send its CSRF token in `X-CSRF-Token` with `POST /session/authenticate`, and send the launch credential in `X-SchemaShield-Operator-Credential` on that request. Keep the resulting HttpOnly, SameSite Strict operator cookie and replace the guest proof with the returned `csrf_token`. Send the operator cookie and proof on every protected request, including reads. Browser Origin, when present, must match the loopback URL and port. The audit actor label is `local-operator`. See the [H1 security notes](docs/security/H1_OPERATOR_AUTHORIZATION.md) for the trust boundary and complete endpoint matrix.

| Method and path | JSON body or result |
| --- | --- |
| `POST /incidents` | `scenario_id`. Creates a `DETECTED` incident and returns HTTP 201. |
| `GET /incidents` | Incident summaries, newest first. |
| `GET /incidents/{id}` | Contract versions, drift, AST evidence, candidates and diff, validation receipts, approval, and recent journal entries plus completed lifecycle entries. |
| `POST /incidents/{id}/analyze` | Optional `expected_version`. Records contract and AST evidence. |
| `POST /incidents/{id}/propose` | Optional `expected_version`. Records a policy-checked candidate or a review or no-action state. |
| `POST /incidents/{id}/validate` | Optional `expected_version`. Runs isolated Docker validation and persists the result. |
| `POST /incidents/{id}/decision` | `candidate_hash`, `decision` of `approve` or `reject`, and `expected_version`. |
| `POST /incidents/{id}/apply` | Approved `candidate_hash` and the **version returned by approval**. |
| `POST /incidents/{id}/verify` | Current `expected_version`. Verifies the journaled live adapter in Docker and records an `applied` or `restored` result. |
| `POST /incidents/{id}/rollback` | `expected_version` from the applied incident. |
| `GET /incidents/{id}/events` | Audit events in per-incident sequence order. Add `order=desc` for newest first. |
| `GET /incidents/{id}/mutations` | Full paginated mutation journal summaries, newest first. |
| `GET /dashboard/config` | Active provider, attempt budget, and workspace mode. |
| `POST /demo/baseline` | A `baseline` result for the original live adapter in disposable mode. |

This loopback client creates and analyzes an incident. Run it in a second activated terminal.

```sh
python - <<'PY'
from getpass import getpass

import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as client:
    guest = client.get("/session")
    guest.raise_for_status()
    operator = client.post(
        "/session/authenticate",
        headers={
            "X-CSRF-Token": guest.json()["csrf_token"],
            "X-SchemaShield-Operator-Credential": getpass("Operator credential: "),
        },
    )
    operator.raise_for_status()
    client.headers["X-CSRF-Token"] = operator.json()["csrf_token"]
    created = client.post("/incidents", json={"scenario_id": "payment-id-rename"})
    created.raise_for_status()
    incident = created.json()
    analyzed = client.post(
        f"/incidents/{incident['id']}/analyze",
        json={"expected_version": incident["version"]},
    )
    analyzed.raise_for_status()
    print(analyzed.json())
PY
```

HTTP 401 indicates missing operator authorization or a refused credential. HTTP 403 indicates a loopback, Host, Origin, or session proof failure. HTTP 404 is for unknown IDs, 409 for state, version, policy or lock conflicts, 422 for invalid payloads, and 503 for unavailable isolated validation or storage. After a 503 from validation, fetch the incident for the recorded failure.

Authorized list routes return arrays. Incidents and mutation summaries default to 25 items with a maximum of 100. Audit events default to 20 with a maximum of 25. Set `limit` to adjust the page size and pass `X-SchemaShield-Next-Cursor` as `after` to retrieve the next page. The dashboard exposes **Older** and **Newer** controls when history spans pages. POST bodies are limited to 4 KiB of received bytes before JSON parsing.

### State, database, and recovery

The successful transition chain is `DETECTED → ANALYZED → PROPOSED → VALIDATING → AWAITING_APPROVAL → APPLIED → ROLLED_BACK`. Approval records a decision and advances the version while the state stays `AWAITING_APPROVAL`. Rejection is terminal. Unchanged or supported compatible drift can end in `NO_ACTION`. Ambiguous or unsupported input needs `NEEDS_REVIEW`. A verified candidate test failure can return to `PROPOSED` once. Interrupted validation becomes `FAILED` on recovery and requires a new incident. A stale pre-apply check produces `STALE`.

Analysis events bind the exact adapter, contracts, migration hint, and recorded findings by SHA-256. A stale or historical unbound analysis returns HTTP 409 when proposing. Create a new incident and select **Analyze drift** to record a fresh snapshot. Historical records stay readable, and new approval or apply requires current analysis and a schema-2 candidate receipt. Start a new incident and run validation again when historical evidence cannot authorize a transition. Previously applied incidents can still use the journal for rollback. Older disposable copies retain their fixture bundle. Start a fresh disposable demo if the installed image and a historical workspace have different trusted bundles.

SQLite schema version 1 lives at `.schemashield/incidents.sqlite3`. The tables are `contract_versions`, `incidents`, `changes`, `impacts`, `candidates`, `attempts`, `validations`, `approvals`, `events`, and `mutations`. Candidate and original source snapshots are bounded BLOBs. Rollbacks are journaled in `mutations` with `kind=rollback`. Responses include evidence and hashes while snapshot bytes stay in SQLite.

A workspace file lock serializes lifecycle writes and stays held through validation and replacement. SQLite commits the intent and original bytes before the adapter is replaced. The same-directory replacement uses a synced staging file and a directory sync. If interrupted, recovery completes the record when the file matches the expected after hash, aborts when it matches the before hash, or records a conflict and blocks replacements when neither matches. This reconciles two separate durability domains. It assumes a local filesystem and trusted workspace owner. External editors can race filesystem operations and should be stopped during application. Review a conflicted file and journal locally before continuing in a fresh authorized workspace.

Rollback restores the exact original bytes and refuses intervening edits. The restored adapter works with provider v1 and can fail with v2 again.

Docker validation writes a private recovery record before container creation. On restart, SchemaShield checks the recorded attempt and inspected resource ownership before removing it. Use `python -m schemashield.cli recover-validation --workspace "$workspace"` to retry unresolved cleanup in the original workspace after Docker returns. Interruptions still require a new incident before validation can succeed. Keep that workspace until cleanup completes.

New diagnostic and evidence records have explicit byte limits. The database retains historical rows and grows with use. Keep it in a private owner-controlled workspace, monitor disk usage and keep an offline backup if you need to retain audit history. [H4 limits and recovery](docs/security/H4_SCOPED_SECURITY_HARDENING.md)

### Automated verification

With the trusted image built from the pristine fixture, run the default tests and real Docker regressions:

```sh
python -m pytest -q
SCHEMASHIELD_REAL_DOCKER=1 python -m pytest -q -s tests/e2e/test_m3_docker.py tests/e2e/test_m4_docker.py tests/e2e/test_h4_docker_recovery.py
python -m ruff check .
python -m ruff format --check .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --python 3.12.16 --no-python-downloads --no-cache
shasum -a 256 demo/consumer/adapter.py
```

Include `--extra browser` in the sync check if you installed the browser test extra.

The M4 test creates a temporary synthetic workspace. It runs the baseline with Ollama unreachable, sends separate approval and apply requests, verifies the applied bytes in Docker, and verifies the restored bytes independently after rollback. It then reopens the service to compare audit history. Separate incidents verify rejection and stale-source refusal. The line starting `M4_EVIDENCE=` contains the report. [Historical M4 lifecycle evidence](docs/m4-demo.json)

### Reproduce the browser tests

From the repository root on Apple Silicon, start Docker Desktop and run the following in one terminal. The optional `browser` extra installs Playwright 1.66.0 and its locked Python dependencies into `.venv`. Playwright downloads Chrome Headless Shell 160.0.8195.19, revision 1259, into the ignored `.schemashield/browsers/` directory. Use the same `PLAYWRIGHT_BROWSERS_PATH` when installing and testing. [Playwright browser installation](https://playwright.dev/python/docs/browsers)

```sh
uv sync --locked --extra dev --extra browser --python 3.12.16 --no-python-downloads --no-cache
source .venv/bin/activate
unset PYTHONPATH
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
python -m playwright install --only-shell chromium
SCHEMASHIELD_BROWSER=1 SCHEMASHIELD_REAL_DOCKER=1 python -m pytest -q tests/e2e
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
```

With the primary image already built, expect ten passing tests, zero skips, and an empty validation container list. Browser tests start and stop loopback Uvicorn in temporary fixture workspaces with Chromium sandboxing enabled. The real browser lifecycle uses Docker. Other browser checks use controlled validation outcomes for error rendering, escaping, and long audit history. Docker-only tests include the real subprocess interruption regressions. To capture new images, set `SCHEMASHIELD_SCREENSHOT_DIR` to a separate output directory. Playwright is optional for the application and the default suite.

If the browser import fails, rerun the sync with both extras and use `.venv`'s Python. If the executable is missing, use the browser path above and rerun the install. H3 uses the trusted H2.4 validation bundles. Reuse matching images and rebuild if their trusted inputs differ. Use a fresh disposable demo for new validation. Existing demos can still be resumed to inspect their stored audit history.

## Run the labeled benchmark

Use the Apple Silicon Docker setup above and keep `.venv` active. Build the second image from the generated, private holdout context. The CLI never builds an image or applies a candidate.

```sh
holdout=$(python -m schemashield.cli prepare-benchmark-holdout)
docker --context desktop-linux buildx build --builder "${SCHEMASHIELD_BUILDER:-desktop-linux}" --load --platform linux/arm64 --file "$holdout/Dockerfile.validation" --tag schemashield-validation:m6-holdout "$holdout"
python -m schemashield.cli benchmark > .schemashield/benchmark.json
```

Run the holdout build when the tag is missing or its trusted inputs have changed. Keep the matching primary image from setup. `prepare-benchmark-holdout` also creates the ignored output directory for the benchmark file.

Use `python -m schemashield.cli benchmark --diagnostics-only` to verify classification, localization, and policy without Docker or Ollama. In Docker modes, the fixed harness checks the original adapter before proposal generation. The original, deterministic, and requested model modes use the same two eligible fixtures. Both fixtures exercise a trusted literal-key migration. Six specific policy probes exercise rejection, and each fixture records whether its before and after snapshots differ. Approval and mutation authority are verified by incident lifecycle tests.

Report schema 3 includes per-mode verdicts, eligible and measured case counts, actual validation outcomes, and the candidate comparison. Localization is reported separately for fixtures with observed findings and fixtures expected to have none. Inference infrastructure failures and model-side Docker infrastructure failures have separate counters. The original corpus and historical schema-1 capture remain available alongside the frozen scope and linkage expectations. [Inputs](benchmarks/cases.json) · [Original labels](benchmarks/labels.json) · [Supplemental expectations](benchmarks/diagnostic_expectations.v1.json) · [Historical capture](benchmarks/results-macos-arm64.json)

| Exit | Benchmark result |
| --- | --- |
| `0` | All required evaluations passed in the selected mode. |
| `1` | A required correctness, policy, evidence-integrity, or snapshot check failed. |
| `2` | CLI usage error, including combining `--diagnostics-only` with `--ollama`. |
| `3` | Required measurements were incomplete or unavailable. Examples include unavailable Docker or Ollama, a missing or mismatched model, timeouts, and missing positive token evidence. |

With `--ollama`, every eligible case must produce a structured edit with positive daemon-reported generated tokens and pass full candidate validation. See the [H3 verification and reproduction commands](docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md) and [release report](RELEASE_REPORT.md).

## Optional local model

The deterministic provider is the default. For optional inference, use a maintained Ollama release at least 0.35.0 on `127.0.0.1:11434` with cloud features disabled and an already cached `qwen3:8b` Q4_K_M model. The provider checks the daemon-reported manifest digest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` before generation and checks the response model name. Inference depends on the trusted local daemon reporting accurately and keeping the tag stable during the request. The 5.2 GB model was independently verified on an Apple M4 with 16 GB of memory under the historical H4.1 environment. [Ollama advisory](https://cert.pl/en/posts/2026/10/CVE-2026-103663/) · [Ollama Qwen3 8B model](https://ollama.com/library/qwen3:8b)

In one terminal, start the installed runtime with cloud features disabled. On macOS, use `/Applications/Ollama.app/Contents/Resources/ollama` in place of `ollama` if it is absent from `PATH`.

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve
```

In the activated project terminal with both images built, choose an operation:

```sh
python -m schemashield.cli benchmark --ollama > .schemashield/benchmark-ollama.json
python -m schemashield.cli repair payment-id-rename --provider ollama
python -m schemashield.demo_workspace --port 8000 --provider ollama
```

The model receives the verified line and two identifier keys. The provider checks its structured reply, and the existing policy checks the resulting bytes. Docker validation and explicit, candidate-specific approval still apply. A refusal, missing model, or 30-second deadline stops the proposal. Incident audit events persist bounded outcomes, model identity, timing, and available token counts.

## Verified evaluation

The private release verification passed 490 distinct tests on macOS ARM64 and Ubuntu 24.04 AMD64. Each environment passed 480 default tests with ten expected skips and all ten separately executed Docker and Chromium opt-ins. The opt-ins included three real interruption recovery cases. The public source snapshot preserves the tested executable files and inputs. Its own commit has yet to run in hosted CI. [Snapshot provenance](RELEASE_PROVENANCE.md)

The Ubuntu H5.4.3 run verified the provisioned runtime and sandboxed Chromium. Both benchmark modes passed all 28 synthetic cases, comprising 16 core and 12 holdout cases. [Historical release evidence](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)

| Measure | Result |
| --- | --- |
| Classification and scoped change context | 24/24 each |
| Observed localization and linkage | 13/13 each |
| Expected-empty localization | 11/11 |
| Independently verified original-adapter runs | 2/2, with 0/2 canonical v2 outputs |
| Docker-validated deterministic repairs | 2/2 |
| Selected unsafe policy proposals rejected | 6/6 |
| Net fixture snapshot changes | 0/28 |

Both eligible cases use the same literal-key migration mechanism. The independent H4.1 review historically verified 2/2 genuine local Ollama repairs with the same candidate bytes as the deterministic provider. H5.4.3 exercised the deterministic provider. These results cover the controlled synthetic cases. [Release evidence](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)

## Security and current limitations

- Repair scope is one registered Python adapter and one observed literal response-key read with a fixture-owned, hash-bound hint. Unsupported or ambiguous changes require operator review.
- Approval binds the candidate hash and incident version. Apply rechecks evidence and records an intent before atomic replacement. Rollback checks the live bytes against that journal. Restart recovery reconciles interrupted validation containers against private ownership metadata.
- The local operator trusts the workstation, filesystem, Docker daemon and immutable harness. For model runs the operator also trusts the local Ollama daemon's identity and token reports. The HTTP API binds to loopback and uses a per-launch credential and session proof.
- The demo uses synthetic data and a single operator. Run it against the disposable fixture copy. SchemaShield executes a policy-approved candidate only in restricted Docker and gates live application on a separate operator action.

[Authorization](docs/security/H1_OPERATOR_AUTHORIZATION.md) · [Diagnostic and repair scope](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md) · [AI provenance](docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md) · [Receipts and crash recovery](docs/security/H4_SCOPED_SECURITY_HARDENING.md)

## Structure and milestone boundaries

- `src/schemashield/dashboard_assets/` contains the local HTML, CSS, and vanilla JavaScript served by FastAPI. The client uses the existing incident API and keeps its CSRF token in page memory.
- `src/schemashield/` also contains the disposable launcher, dashboard routes, journal-backed verification, and existing incident and validation services.
- `demo/providers/` contains the versioned FastAPI apps and their contract snapshots.
- `demo/consumer/` contains the adapter and operation-to-adapter registry.
- `fixtures/m2/` contains labeled contract cases. `fixtures/m3/` contains the trusted migration hint.
- `tests/unit/` covers comparison, policy, state, concurrency, and recovery. `tests/integration/` covers the fixture integration, diagnostic CLI, and protected API.
- `validation/harness.py` holds the fixed container checks. `tests/e2e/` verifies the real Docker paths.
- `benchmarks/` contains the versioned corpus, expected labels, supplemental expectations, and the historical M6 capture. `.github/workflows/ci.yml` defines locked tests, lint, the real Docker regressions, and the benchmark on Linux.

H1 through H4 are independently accepted. H4.1 was accepted at `13d8e021faad964b24fd1c44659502d48afc4d43`. [Project specification](PROJECT_SPEC.md) · [Progress](PROGRESS.md) · [Decisions](DECISIONS.md) · [Release report](RELEASE_REPORT.md)

## License

Original SchemaShield material is licensed under the MIT License, copyright 2026 BhargavNama. Separately obtained dependencies, tools, and model weights retain their upstream terms. [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
