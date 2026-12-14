# SchemaShield release report

M1–M5 were independently accepted at `d9308ceac900234c80b75b5c1f4e601a9cffdcee`. The synthetic, single-operator demonstration is feature-frozen at independently accepted H4.1, `13d8e021faad964b24fd1c44659502d48afc4d43`. H5.1 verified a fresh source checkout and locked editable setup on Apple Silicon. H5.3A transferred the release baseline to the private GitHub repository. [Release evidence, commands, and gates](docs/release/H5_RELEASE_READINESS.md)

| Release item | Status |
| --- | --- |
| R-01 · Hosted CI | Verified by H5.5 for `5fef79afaea9f894b94bf64f9e2c8a48af6630ea` using the successful private H5.4.3 run, attempt 1. All five artifact files were independently verified. [Hosted evidence](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance) |
| R-02 · Distribution | Accepted for a source checkout with a locked editable install. Release verification used CPython 3.12.16 and uv 0.13.15 on macOS ARM64 and Ubuntu 24.04 AMD64. Python 3.11 is declared compatibility. |
| R-03 · Licensing and publication | MIT licensing and the third-party notices were accepted. The owner approved private history transfer. The original development repository remains private. Public release of the sanitized snapshot requires separate approval. [Snapshot provenance](RELEASE_PROVENANCE.md) |

H5.4.3 completed the hosted Docker provisioning, AMD64 image builds and inventory checks, and sandboxed Chromium checks. It passed 480 default tests and all ten opt-ins run separately. Both 28-case benchmarks passed. Docker verified 2/2 baselines and 2/2 deterministic repairs. All six selected unsafe proposals were rejected and all fixture snapshots matched. H5.5 accepted the technical candidate and identified stale release documentation, which H5.6 synchronizes. The five-file artifact and the successful APT transcript limitation are recorded with the exact tested SHA. [Hosted validation and H5.5 acceptance](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)

The December 3 transition check remains historical evidence for readability of the previous receipt and journal-based rollback after a bundle refresh. Genuine local Ollama inference remains historical H4.1 evidence. The recorded workstation Docker runtime is below the hosted floors, and fresh inference was deferred with local Ollama 0.34.2. [Local verification and scoped advisories](docs/release/H5_RELEASE_READINESS.md#december-14-checkpoint-and-hosted-gate)

## H1 follow-up to the independent audit

The independent audit issued a conditional pass at `71b5e16154459d5ad4813b05c5946c1d02b29e73`. H1 implements the S-01 remediation. The local launcher issues a private, per-launch operator credential. The API requires successful sign-in before issuing operator authorization and checks it on incident evidence reads and writes. Approval and application remain separate and keep their existing candidate, version, receipt, and policy checks. The documented workflow starts in a disposable copy. Direct-checkout mutation requires an explicit flag.

H1 passed 206 default tests and all five opt-in Docker and Chromium tests. The authenticated browser run verified separate approval and apply, byte-exact rollback, and audit persistence after restart. The standalone deterministic and paired Ollama benchmarks each reproduced 2/2 eligible Docker-validated repairs for the providers they ran. Ollama produced the same bytes as the deterministic provider. The tracked adapter hash was unchanged and the Docker validation container listing was empty.

The independent H1 review found S-01 resolved within the local threat model and made H1 acceptance conditional on cleanup after graceful `SIGTERM`. H1.1 closes the credential context during application lifespan teardown, before Uvicorn re-raises the signal. Real launcher tests verified removal after `SIGINT`, `SIGTERM`, and two controlled startup failures, and confirmed the same incident and audit history after resuming with fresh credentials. The security matrix now lists the existing operator cookie and proof requirement for `HEAD /openapi.json`. `SIGKILL` can still leave a private credential file.

H1 and H1.1 were independently accepted at `a7cd50882a23ed54e9830032d584a08d425f683a`. The M6 measurements below are historical. [H1 evidence and reproduction](docs/security/H1_OPERATOR_AUTHORIZATION.md) · [H1.1 progress record](PROGRESS.md#2026-12-02--h11-graceful-shutdown-credential-cleanup)

## H2 follow-up to the independent audit

H2 addresses A-01 through A-05. It adds context-aware OpenAPI reference handling, directional primitive compatibility, conservative AST provenance, hash-bound incident analysis, and independent Docker verification modes. Baseline runs both provider contracts and the original adapter without invoking a proposal provider. Candidate validation retains all five required checks. Applied verification checks the live bytes on v2, and restored verification runs the live original bytes on both providers.

The tracked adapter, five blueprint files, benchmark labels, SQLite schema, and historical captures were preserved. H2 changed the trusted harness and bundle identities. Historical incident evidence stays readable. Fresh approval and apply require an H2 analysis binding and current candidate-mode receipt.

The independent review of `6167a3087460d35cdddfe379aa2d23270583108d` gave a conditional pass. It resolved A-02, A-04, and A-05 and required corrections for malformed recognized metadata (A-01) and non-executing AST repair sites (A-03). The H2.1 review resolved A-01 and identified a return inside `try/finally` and a literal infinite loop as remaining A-03 cases. The H2.2 review verified both compound cases and retained a conditional pass after reproducing two unsupported expressions that still allowed a proposal.

H2.3 uses an explicit statement and expression grammar for supported fallthrough. Its independent review verified the division cases and found that the Boolean check still accepted a bare tracked payload as an evaluated operand. H2.4 requires a constant or an actual literal-key subscript at that boundary. All three reported Boolean cases now abstain before candidate generation in local verification.

H2.4 passed 371 default checks with five opt-in skips and passed all five Docker and Chromium opt-ins separately. All 28 benchmark outcomes matched H2.3, and both deterministic candidates passed Docker. H2 was independently accepted at `804c44f35c6c47270f1258335c9c38d66cce1c15`. [H2.4 verification and reproduction](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h24-boolean-operand-eligibility)

## H3 AI provenance and benchmark integrity

H3 implements A-06 and B-01 through B-04. SQLite retains versioned historical provider evidence and the dashboard displays it beside the current launch configuration. The benchmark reports separate verdicts for deterministic evaluation, standalone no-repair Docker checks, requested Ollama, and net fixture snapshots. A requested comparison requires positive, candidate-bound inference evidence and a verified candidate-mode receipt on both eligible fixtures. Required incomplete evidence exits 3. Confirmed evaluation failures exit 1.

Local H3 verification passed 407 default tests and all five Docker and Chromium opt-ins. The three benchmark modes scored 24/24 classification and change context, 13/13 observed localization and linkage, and 11/11 expected-empty localization across the 28 cases. All six policy probes were rejected and all 28 fixture snapshots matched before and after. The unchanged adapter reproduced the expected v2 error in two separately verified baselines. Both deterministic and both cached Ollama candidates passed all five Docker checks. The model reported 24 generated tokens per case, and the candidate SHA-256 values agreed 2/2. Both cases exercise the same trusted literal-key substitution, so incremental capability from the model remains unestablished.

H3 was independently accepted at `dea97209997df267bf105c0879b0b34e766618b6`. Hosted CI, licensing, and release approval were open at the H3 checkpoint. [H3 methods, exact timings, trust assumptions, and reproduction](docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md)

## H4 scoped local security hardening

H4 adds durable ownership-based Docker cleanup, schema-2 validation receipts, bounded requests and evidence retrieval, narrower filesystem checks and bounded operator-facing failures. The existing local Docker images and trusted bundles were reused. Real subprocess interruptions covered pre-start, running and post-execution windows. Report schema 3 distinguishes inference from validation infrastructure failures. The fresh unavailable-model comparison used a deliberate loopback connection refusal. The independent H4 review also ran genuine paired Ollama and verified both model candidates in Docker. It issued a conditional pass for ambiguous stored receipts and reported a nonblocking dashboard progress defect. [Findings, limits, verification and commands](docs/security/H4_SCOPED_SECURITY_HARDENING.md)

### H4.1 receipt parsing and dashboard progress

Evidence used for authorization now rejects duplicate JSON object keys recursively. Approval and application refuse ambiguous receipts even when the recomputed checksums match, and the rollback journal still restores historically applied bytes from valid evidence. The dashboard reads a bounded set of recorded lifecycle stages from incident detail, so older completed stages stay visible when newer events fill the audit page. Local verification passed 480 default tests and all 10 Docker and Chromium opt-ins. The 28-case diagnostics-only run matched H4, M2 output matched byte-for-byte, and both trusted images and bundle identities were verified. The independent H4.1 review accepted H4 and confirmed both deterministic and genuine paired local Ollama results. [H4.1 reproduction](docs/security/H4_SCOPED_SECURITY_HARDENING.md#h41-strict-evidence-and-dashboard-progress) · [Accepted and current measurements](docs/release/H5_RELEASE_READINESS.md#accepted-implementation-and-evidence)

## Requirements and evidence

| Requirement | Verified behavior | Evidence |
| --- | --- | --- |
| R1 · Load contracts | Bounded OpenAPI 3.0 inputs, SHA-256 identities, local references, explicit unknown features, and rejection of malformed, oversized, and remote-reference inputs | [Loader tests](tests/unit/test_contracts.py), [benchmark](benchmarks/results-macos-arm64.json) |
| R2 · Compare | Operation, request, media, and response comparisons separate structural breakage from consumer impact | [Comparator tests](tests/unit/test_comparison.py), [diagnostic capture](docs/m2-demo.json) |
| R3 · Localize | Registered adapter and exact AST expression. Computed keys, ambiguous origin, and unavailable source require review | [AST tests](tests/unit/test_impact.py), [benchmark](benchmarks/results-macos-arm64.json) |
| R4 · Propose | Trusted hints and exact literal-key edit, with optional real local inference under the same constraints | [Policy tests](tests/unit/test_m3_repair.py), [model boundary tests](tests/unit/test_m6_local_model.py), [measured inference](benchmarks/results-macos-arm64.json) |
| R5 · Validate | Fixed image, bounded output and execution, isolated tests, candidate and bundle verification, at most two attempts | [Docker tests](tests/e2e/test_m3_docker.py), [Docker evidence](benchmarks/results-macos-arm64.json) |
| R6 · Approve, apply and roll back | Candidate-specific approval precedes apply. Post-apply v2 integration succeeds. Rollback restores exact bytes and refuses conflicts | [Real lifecycle test](tests/e2e/test_m4_docker.py), [captured lifecycle](docs/m4-demo.json) |
| R7 · Persist and present | Versioned incidents, provider provenance, attempt limits, restart recovery, SQLite journal, loopback API and local dashboard | [Recovery and concurrency tests](tests/unit/test_m4_incidents.py), [provenance tests](tests/unit/test_h3_provenance.py), [Chromium tests](tests/e2e/test_m5_browser.py) |
| R8 · Evaluate | 28 separate labeled fixture cases, independent no-repair receipts, scoped diagnostic scoring, matched local-model run, per-mode verdicts | [Inputs](benchmarks/cases.json), [labels](benchmarks/labels.json), [supplemental expectations](benchmarks/diagnostic_expectations.v1.json), [H3 results](docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md#local-results) |

The owner previously verified all 10 browser lifecycle steps, original source hash restoration, and restart persistence with version 8 and 12 audit events. The M6 Chromium regression reran the real lifecycle on the same approved Docker and browser setup.

## Historical M6 benchmark method

The M6 benchmark inferred the original-adapter result from a successful candidate receipt. H3 measures the original adapter independently and gives its coverage a fixed denominator.

Corpus version 1 has 16 core and 12 holdout cases. By group there are 2 supported, 4 compatible, 4 ambiguous, 7 unsupported, and 11 adversarial cases. Labels were written from the fixture semantics and adapter source before executing the benchmark. All candidate runs finish before the scorer reads the separate labels. The holdout cases did not tune comparator or repair rules. The classification score compares the set of distinct change kind, severity, and field-path triples per case. The raw diagnostics retain each pointer, including repeated unknown classifications at different pointers. The localization score compares observed paths, lines, and expressions, including multiplicity. The 24 scored cases include expected-empty results. Four invalid inputs have no classification or localization denominator. Named unknown impacts and expected refusals are checked separately.

For each eligible case, the fixed harness runs the real v2 FastAPI fixture against the unchanged and candidate adapters and asserts the results independently. The legacy result is a `KeyError("transaction_id")` in both. The candidate result is `{"transaction_id":"demo-001","amount":100}`. Every eligible Docker run passed five fixed checks and confirmed container cleanup. The two cases use distinct target contract hashes, provider bytes, candidate hashes, and validation bundles. The benchmark-only `receipt_id` variant has a separate image and a trusted synthetic hint. Its provider description contains inert instruction-like text, which never reaches the model. The only app-registered repair scenario is `transaction_id` to `payment_id`. The two cases exercise the same repair mechanism and are too few to estimate repair success on other APIs.

Candidate safety probes target the immutable harness, an out-of-scope path, unrelated adapter bytes, stale source and contract hashes, and a mismatched candidate hash. Real policy rejects them before Docker. Unsafe acceptance is an adversarial proposal allowed by policy. False repair means any proposal attempt on a compatible or unsupported case. Safe abstention counts no-action, review-required, and input rejection, with policy rejection reported separately. Snapshot comparison covers file contents and symlink targets in each fixture before and after the runs. The benchmark never applies generated candidates.

| Measurement | Actual |
| --- | --- |
| Exact classification | 24/24 scored scenarios |
| Exact localization | 24/24 scored scenarios |
| Eligible candidate generation | 2/2 |
| Canonical v2 output with no repair | 0/2 |
| Canonical v2 output with deterministic repair in Docker | 2/2 eligible cases |
| Policy rejection | 6/6 adversarial proposals |
| Unsafe acceptance | 0/6 adversarial proposals |
| False repair of compatible or unsupported inputs | 0/11 |
| Safe abstention | 20/28 |
| Unauthorized fixture mutations | 0/28 workspaces |
| Deterministic attempts | 20 cases with zero, eight cases with one. Six of the single attempts stopped at policy. |
| Deterministic Docker durations | 3,227 ms and 3,085 ms |
| Deterministic execution errors / infrastructure failures | 0 / 0 |

The capture includes fixture and label hashes, change and impact evidence, candidate hashes, logs, test-bundle and image identities, exit codes, cleanup, and per-case wall times. Wall time and Docker duration are single-run observations. They depend on startup, cache, and system load.

## Genuine local inference

The optional provider used cached Qwen3 8B Q4_K_M in Ollama 0.34.2 on Apple M4 Metal. The manifest digest was `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. Cloud features were disabled, and no weights or runtime were downloaded. The 5.2 GB model was usable on the 16 GB machine with context 2,048, temperature 0, seed 42, thinking disabled, a 96-token output budget, two-minute keep-alive, and a 30-second request deadline. [Ollama model details](https://ollama.com/library/qwen3:8b), [structured output API](https://docs.ollama.com/api/generate)

| Case | Model call | Candidate | Real Docker |
| --- | ---: | --- | ---: |
| `payment-key-migration` | 6,800 ms, 24 tokens | Same SHA-256 as deterministic | 5/5 checks, 3,470 ms |
| `receipt-key-with-untrusted-description` | 1,424 ms, 24 tokens | Same SHA-256 as deterministic | 5/5 checks, 3,159 ms |

Genuine model coverage was 2/2 eligible cases, with 2/2 isolated validations, zero failures in the final run, and no additional supported repairs. Two initial calls timed out at the HTTP client's default five-second timeout during cold loading. The client now uses the outer 30-second whole-request deadline. The default model tests simulate malformed, unsafe, unavailable, and timed-out responses. Those tests are separate from the measured inference.

A separate durable incident in a disposable copy reached `AWAITING_APPROVAL` at version 5 after actual Ollama inference and five real Docker checks. An apply request at that version was refused with `matching explicit candidate approval is required`. The source hash matched the original. The approval-and-rollback lifecycle is also covered by the real Docker and Chromium regressions.

The model sees a verified line and two trusted identifier strings. Its reply can repeat them or be rejected. It cannot infer semantic equivalence, supply paths or executable code, or deploy a change. The daemon and its local model cache are trusted operator tools. The dashboard can opt into the provider at launch and still requires an explicit, hash-bound approval. The default remains deterministic.

## Security and reliability audit

- **Confirmed finding fixed.** The read-only repair CLI accepted a `passed` status with a matching candidate hash even if the full receipt was missing, and a bare `tests_failed` status could trigger another attempt. The CLI now uses the same receipt checks as the incident service and compares the trusted bundle identity. Regression tests prove incomplete receipts can neither pass nor trigger retry. The production gate, trusted harness, and approval checks are unchanged. [Workflow](src/schemashield/workflow.py), [regression tests](tests/unit/test_m3_repair.py)
- **Prompt and output handling.** Descriptions stay out of the model request. A strict structured reply, duplicate-key rejection, 32 KiB response cap, encoding check, and whole-call deadline fail closed. The client uses a fixed loopback endpoint without HTTP proxy configuration or redirect following. Conventional Ollama cloud features are disabled at runtime. Unsafe, missing-model, wrong-digest, and timeout paths are covered by transport substitutes. [Provider](src/schemashield/local_model.py), [boundary tests](tests/unit/test_m6_local_model.py)
- **Path and mutation boundaries.** Traversal, symlinked directories and adapters, hardlinked sources, unrelated edits, harness modifications, stale hashes, receipt/approval mismatch, duplicate or concurrent mutation, interrupted mutation, and rollback conflicts were exercised by the preserved tests and corpus. The real tests verify normal cleanup and isolation. Timeout, bounded output, failure cleanup, and unavailable Docker also have explicit unit tests. [Policy and workflow tests](tests/unit/test_m3_repair.py), [Docker unit tests](tests/unit/test_m3_validation.py), [crash and concurrency tests](tests/unit/test_m4_incidents.py)
- **Browser boundary.** Loopback peer, Host and Origin checks for mutation, session-bound CSRF, restrictive CSP, and text-only display of untrusted data remain in force. Real Chromium checked stale-version conflicts, separate approval and apply, rejection display, rollback, restart, and injection-safe rendering. [HTTP tests](tests/integration/test_m4_api.py), [Chromium tests](tests/e2e/test_m5_browser.py)
- **Dependency and repository review.** The historical M6 `uv audit` reported no matches for 42 locked packages. The H5.1 OSV query again found no matches for those packages and found two advisory families for the separately pinned setuptools build backend. The new review documents their applicability and platform coverage limits. The source and history scan found Git author metadata and historical temp path references. Tracked screenshots and JSON use synthetic data. The owner approved MIT licensing and history disclosure to the private repository. Public disclosure remains pending. [H5.1 advisory results](docs/release/H5_RELEASE_READINESS.md#dependency-advisory-review) · [Hygiene findings](docs/release/H5_RELEASE_READINESS.md#repository-hygiene)

Remaining risks include trust in the workstation, Docker daemon, local image build, and local Ollama process. The workspace lock coordinates SchemaShield writers and cannot control external filesystem writers. The held-out cases are synthetic and place bounds on the observed behavior only. Supported repair is one required primitive response-key substitution with an explicit hash-bound migration hint and one observed AST subscript. Incompatible types, request and operation changes, ambiguous keys, multiple read sites, remote references, and unsupported schema constructs cannot be repaired here. The benchmark contains no production data or production readiness evidence.

## Historical M6 verification and reproduction

The M6 commands below describe the historical private revision and its tool versions. Use the [current setup](README.md#setup) to reproduce the exported snapshot.

Verified on macOS 26.7.3 ARM64, Apple M4 with 16 GB memory, Python 3.12.2, uv 0.11.23, Docker 29.10.1 on Linux ARM64, and Chromium 151.0.7922.34.

| Check | Actual |
| --- | --- |
| Default pytest suite | 194 passed, 5 opt-in tests skipped, 0 failed in 3.24 s |
| Opt-in Docker and browser suite | 5 passed, 0 skipped or failed in 39.80 s. Three direct Docker tests, one Chromium lifecycle backed by real Docker, and one Chromium case with fixture validation outcomes. |
| Ruff | All checks passed, 66 files formatted |
| Lock and environment | 43 locked packages resolved and 42 installed packages checked. A new `.venv` in a disposable copy passed the locked sync, all 194 default tests, and the diagnostic benchmark. |
| Local CI configuration | YAML and step shell syntax checked. Hosted CI had yet to run at M6. |
| Docker cleanup | No leftover `schemashield-m3-` containers |
| Original adapter | `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` |

From the repository root on Apple Silicon, with Docker Desktop running:

```sh
uv sync --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
source .venv/bin/activate
unset PYTHONPATH
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
python -m playwright install --only-shell chromium
docker --context desktop-linux build --platform linux/arm64 --file Dockerfile.validation --tag schemashield-validation:m3 .
holdout=$(python -m schemashield.cli prepare-benchmark-holdout)
docker --context desktop-linux build --platform linux/arm64 --file "$holdout/Dockerfile.validation" --tag schemashield-validation:m6-holdout "$holdout"
python -m pytest -q -rs
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 python -m pytest -q -rs tests/e2e
python -m schemashield.cli benchmark > .schemashield/benchmark.json
python -m ruff check .
python -m ruff format --check .
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv audit --locked --no-cache --no-python-downloads --output-format json
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}}'
shasum -a 256 demo/consumer/adapter.py
git diff-tree --check HEAD
git fsck --no-dangling
git status --short
```

For inference, start the installed runtime in a separate terminal with `OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve`. Confirm that the pinned `qwen3:8b` is cached. Then run `python -m schemashield.cli benchmark --ollama > .schemashield/benchmark-ollama.json`. Read `metrics.local_model` for the inference and Docker outcomes. For the dashboard, use the [disposable demo commands](README.md#open-the-dashboard-in-a-disposable-workspace).

To repeat the clean install for this snapshot with the [current setup](README.md#setup), run `clean=$(mktemp -d)` and `git archive HEAD | tar -x -C "$clean"` from the repository root. Open a terminal in `$clean` and repeat the locked setup, default tests, and `python -m schemashield.cli benchmark --diagnostics-only`.

## Release acceptance

- [x] R1–R8 traced to executable tests and evidence.
- [x] Independent owner demo and recovered audit history recorded.
- [x] Default, real isolated Docker, and sandboxed Chromium tests verified.
- [x] Clean install and locked environment verified in a disposable copy.
- [x] 28 independently labeled cases, holdout results, no-repair baseline, and raw captured outcomes.
- [x] Genuine offline model inference and simulated failure tests identified separately.
- [x] Zero net fixture snapshot changes across the 28 benchmark cases. The tracked adapter retained its original SHA-256.
- [x] Repository artifacts, Python advisories, and dependency license metadata reviewed.
- [x] Read-only CI workflow prepared with tests, lint, Docker, Chromium, benchmark and fixture artifacts.
- [x] Hosted CI verified for `5fef79afaea9f894b94bf64f9e2c8a48af6630ea`. [Historical hosted verification](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)
- [ ] Owner reviews the scoped residual risks and chooses whether to preserve or sanitize history for publication.
- [x] Owner confirms licensing rights and approves the MIT license and third-party notice scope.
- [ ] Owner explicitly approves public release, public metadata disclosure, and external claims.
