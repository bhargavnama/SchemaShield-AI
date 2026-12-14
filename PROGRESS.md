# SchemaShield progress

## 2026-12-01 · M1 foundation and reproducible broken integration

**Status: complete.** M1 establishes an editable local package and reproduces a provider contract change that breaks the legacy consumer. The v1 consumer output remains `{"transaction_id":"demo-001","amount":100}`. The v2 provider returns a valid `{"payment_id":"demo-001","amount":100}`, and the old adapter raises exactly `KeyError("transaction_id")`.

### Environment verified

| Item | Observed |
| --- | --- |
| OS | macOS 26.7.3 (25G342), Darwin 25.6.0, arm64 |
| Hardware | MacBook Air, Apple M4, 10 CPU cores, 16 GB memory |
| Disk | 72 GiB available on the workspace volume at inspection |
| Python | CPython 3.12.2 used in `.venv`; CPython 3.11.15 also on PATH |
| Toolchain | Git 2.54.0 (Apple Git-157), uv 0.11.23, pip 26.0.1, pyenv 2.6.26, Homebrew 6.0.1 |
| Docker | `docker` and Compose CLI unavailable; Docker CLI checks exited 127 |
| Starting workspace | Five blueprint files, no Git repository, no virtual environment |

### Setup and verification

The Python commands below ran after `source .venv/bin/activate`.

| Command or check | Exit | Evidence |
| --- | ---: | --- |
| `git init --initial-branch=main` | 0 | Created local Git metadata after permission approval. Author and committer identity checks succeeded. |
| `uv venv --python 3.12.2 --no-python-downloads --no-cache .venv` | 0 | Created the workspace virtual environment with the installed interpreter. |
| `uv lock --python 3.12.2 --no-python-downloads --no-cache` | 0 | Resolved 40 packages. The lock includes distribution hashes. |
| `uv sync --locked --extra dev --python 3.12.2 --no-python-downloads --no-cache` | 0 | Installed 39 packages for macOS arm64. A resync rebuilt the editable package after the AnyIO test configuration changed. Imported both fixtures and the service from outside the repository, and verified editable-install metadata. |
| `uv lock --check --offline --no-python-downloads --no-cache` | 0 | Validated the committed dependency resolution offline. |
| `uv sync --check --offline --locked --extra dev --python 3.12.2 --no-python-downloads --no-cache` | 0 | Checked 39 packages. No changes needed. |
| Snapshot generation via `python -` | 0 | Called `app.openapi()` on each provider and wrote indented, sorted UTF-8 JSON in `demo/providers/contracts/`. |
| `python -m pytest -q` | 0 | 9 passed, 0 failed, 0 skipped, 0 warnings. |
| `python -m pytest -v tests/integration` | 0 | Listed all nine passing integration cases. |
| `python -m ruff check .` | 0 | All checks passed. |
| `python -m ruff format --check .` | 0 | All files found by Ruff were already formatted. |
| `python -m uvicorn --version` | 0 | Uvicorn 0.55.0 under CPython 3.12.2. |
| `git check-ignore -v .venv/bin/python .schemashield/runtime.db .env .env.local` | 0 | All listed local artifacts matched ignore rules. |
| `shasum -a 256` on the five blueprint files | 0 | Checksums matched the pre-edit inspection. |

The locked stack includes FastAPI 0.165.0, Starlette 1.10.0, HTTPX 0.29.0, Pydantic 2.14.4, AnyIO 4.16.0, both OpenAPI validators at 0.9.0, pytest 9.2.0, and Ruff 0.17.6. The build backend is setuptools 80.9.0. `uv.lock` lists the exact resolved dependency versions.

### Acceptance evidence

| Criterion | Result |
| --- | --- |
| v1 contract and legacy consumer work | Passed. The actual v1 response conformed to its contract and the adapter returned the canonical record. |
| v2 response is valid and the adapter fails on its missing field | Passed. The actual v2 response conformed to its contract and the test asserted `KeyError.args == ("transaction_id",)`. |
| Both snapshots match the served OpenAPI schema | Passed. Both `/openapi.json` responses matched the checked-in snapshots structurally and passed full OpenAPI 3.0 validation. |
| Health endpoint and fixture registry | Passed. The read-only routes returned their expected HTTP 200 responses. The operation registry resolved the legacy adapter for both versions. |
| Required pytest and Ruff checks | Passed. See command results above. |

The integration suite sends requests to the actual FastAPI apps using HTTPX's in-process ASGI transport. Payloads come from the real fixture handlers.

### Setup issues and remaining limitations

- The sandbox blocked initial Git metadata creation (exit 1) and PyPI DNS for the initial lock (exit 2) and sync (exit 1). The approved retries succeeded. An offline lock refresh after the test dependency metadata changed exited 1 because the package metadata was absent from the cache. Refreshing through the approved PyPI route succeeded.
- The first snapshot generation attempt exited 1 because a registry `PurePosixPath` was used for filesystem I/O. Converting it to a concrete local `Path` resolved the error. Initial Ruff checks exited 1 on three files; formatting fixed the reported issues. The first test run passed with a Starlette compatibility warning, resolved by moving the tests to the injected ASGI transport.
- The supplemental loopback smoke check launched Uvicorn with `--host 127.0.0.1 --port 0`. The managed sandbox denied the socket bind (exit 1). The required in-process acceptance tests verified all routes. The README includes an owner-run loopback check.
- Python 3.11 was detected. The suite was run under Python 3.12.2. Docker is a prerequisite for M3.

**Next milestone:** M2, contract comparison and AST impact analysis.

## 2026-12-01 · M2 contract comparison and AST impact analysis

**Status: complete.** M2 compares the locally stored OpenAPI 3.0 contracts and analyzes the registered consumer through its AST. The read-only CLI identifies the removed `transaction_id` field for `GET /payments/demo-001` and the literal read `payload["transaction_id"]` at `demo/consumer/adapter.py:18`. It records the addition of `payment_id` separately and sets `requires_review` to `true`. The [captured JSON](docs/m2-demo.json) includes the contract hashes, change IDs, pointers, and source evidence.

### Baseline and verification

The starting working tree was clean at `1a89c70`. Before editing, the existing Python 3.12.2 environment passed all nine M1 tests, lint, formatting, and both lock checks. Git 2.54.0 and uv 0.11.23 were available. `command -v docker docker-compose` exited 1. The blueprint files, adapter, provider snapshots, M1 tests, dependency configuration, and lockfile matched M1 after implementation.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `python -m pytest -q` | 0 | 79 passed, 0 failed, 0 skipped, 0 warnings. |
| `python -m pytest -q tests/unit` | 0 | 69 passed. |
| `python -m pytest -q tests/integration` | 0 | 10 passed, including all 9 M1 tests and the M2 CLI integration test. |
| `python -m ruff check .` | 0 | All checks passed. |
| `python -m ruff format --check .` | 0 | 32 files already formatted. |
| `uv lock --check --offline --no-python-downloads --no-cache` | 0 | Lock verified, 40 resolved packages. |
| `uv sync --check --offline --locked --extra dev --python 3.12.2 --no-python-downloads --no-cache` | 0 | Checked 39 packages. No changes needed. |
| `python -m schemashield.cli analyze payment-id-rename > docs/m2-demo.json` | 0 | Generated structured output from the two snapshots and actual adapter source. |
| `python -m json.tool docs/m2-demo.json` | 0 | Confirmed valid JSON. |
| `python -m schemashield.cli analyze payment-id-rename \| diff -u docs/m2-demo.json -` | 0 | A fresh report matched the captured JSON byte-for-byte. Ran with `pipefail`. |

One early fixture JSON validation exited 1 from three extra closing braces. Correcting the fixture syntax allowed the labeled cases to run against both the independent OpenAPI validator and the comparator. Initial lint exited 1 on imports and line lengths. Sorting imports, formatting, and wrapping the remaining test literals resolved the diagnostics.

### Acceptance and limitations

- All M2 acceptance criteria passed. Labeled cases cover a removed operation and response field, required request fields, a primitive type change, a compatible addition, and an unsupported composition. Status/media separation, escaped pointers, and change ID stability also passed.
- The loader rejected invalid JSON, malformed supported structures, over-limit input, external references, missing targets, and reference cycles. Array and validation keywords surfaced as unsupported.
- The analyzer reported computed dictionary keys and ambiguous origins as unknown. Tests rejected traversal, unregistered paths, symlinked paths, and hardlinked source. A subprocess ran the actual CLI and verified it located the exact legacy expression without importing the adapter.
- The loader validates the documented OpenAPI subset. AST analysis is limited to the registered consumer and conservative source patterns. Runtime v2 failure is verified separately by the preserved M1 integration test. The suite ran on macOS arm64 with Python 3.12.2.

## 2026-12-01 · M3 controlled repair and isolated validation

**Status: complete.** Started on clean `main` at `b425d69455debdc1984557e5ab2994cc77a10d1c`. Before editing, 79 tests, Ruff, both uv checks, and the byte-for-byte M2 diagnostic comparison passed. The existing Python 3.12.2 virtual environment and lockfile were used throughout.

Docker Desktop 4.101.0, CLI 29.10.1 from `~/.docker/bin/docker`, and Compose v5.8.1 were found. The scoped daemon check confirmed Docker Engine 29.10.1 on Linux ARM64. The trusted image build used CPython 3.12.12 and installed 38 packages from the existing lock.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `docker --context desktop-linux build --platform linux/arm64 --file Dockerfile.validation --tag schemashield-validation:m3 .` | 0 | Built the trusted image. Final image ID `sha256:5bd06ab10369bdcaa60331bd23adfa160720a4fb0cb9f87d40d86b3b4e5aabbb`. |
| `python -m schemashield.cli repair payment-id-rename > docs/m3-demo.json` | 0 | Real validation returned `ready_for_human_review` on attempt 1. Harness exit 0, 5 checks passed, 3,317 ms including cleanup, 1,278 bytes of untruncated log. |
| `python -m pytest -q -rs` | 0 | 125 passed and 2 Docker tests skipped by default. |
| `python -m pytest -q tests/unit tests/integration` | 0 | 125 passed, including all 79 M1 and M2 tests. |
| `python -m pytest -q tests/unit` and `python -m pytest -q tests/integration` | 0 | 115 unit tests and 10 in-process integration tests passed. |
| `SCHEMASHIELD_REAL_DOCKER=1 python -m pytest -q tests/e2e/test_m3_docker.py` | 0 | 2 real Docker tests passed in 4.21 s. They verified candidate output and isolation, plus fail-closed rejection of a stale test bundle. |
| `docker --context desktop-linux container ls --all --filter name=schemashield-m3-` | 0 | No leftover M3 containers. |
| `python -m ruff check .` and `python -m ruff format --check .` | 0 | Lint passed and all files already formatted. |
| `uv lock --check --offline --no-python-downloads --no-cache` and offline `uv sync --check --locked --extra dev` | 0 | 40 resolved packages in the lock and 39 checked in the host environment. |
| `python -m schemashield.cli analyze payment-id-rename \| diff -u docs/m2-demo.json -` | 0 | M2 output matched byte-for-byte. |
| `git diff --check` and preserved-file checks | 0 | No whitespace errors. Blueprint files, live adapter, provider fixtures, lockfile, and M1/M2 tests matched the baseline. |

The initial sandboxed daemon check and sandboxed repair attempt failed with socket permission errors. Scoped approval enabled the local daemon. The first container preflight rejected the network check and cleaned up before adapter execution. A separate restricted probe showed inactive tunnel devices in the fresh network namespace. The corrected check verified that only `lo` was active and routed. The final runtime also verified UID/GID 65532, zero capabilities, no new privileges, seccomp mode 2, read-only root and candidate, and a `nodev,nosuid,noexec` scratch tmpfs. Docker inspect confirmed network mode `none`, 1 CPU, 256 MiB memory and swap ceiling, 64 PIDs, and automatic removal.

The candidate changed only `payload["transaction_id"]` to `payload["payment_id"]` on line 18, leaving `transaction_id` as the canonical output key. The policy counted two changed diff lines. The fixed harness reproduced the original v2 `KeyError("transaction_id")` and verified that the candidate returned `{"transaction_id":"demo-001","amount":100}`.

| Identity | SHA-256 |
| --- | --- |
| Original and final live adapter | `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` |
| Validated candidate | `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` |
| Test bundle | `58303db1b6ee540194ca881555fc8508367c42c58518e1aedf1fe4652d82a729` |

All M3 acceptance criteria passed. The [real Docker transcript](docs/m3-demo.json) records the diff, policy decision, exact identities, isolation settings, and test results. Unit tests exercise mocked daemon failures, timeouts, cleanup failure, candidate test failure, and retry exhaustion. The implementation supports the authorized synthetic fixture and runs deterministically. Human approval, application, and rollback are M4 work.

## M4 durable incidents, approval, and rollback

**Status: complete.** Baseline was clean `main` at `90141cee6fcb7e6a2d57d507f8c0d22dca7db26f`. Before edits, 125 default tests passed, both real M3 Docker tests passed, and an independent M3 repair run matched `docs/m3-demo.json` after removing timing. Ruff, M2 output, and the existing uv lock passed. The host used CPython 3.12.2 and SQLite 3.51.0 on macOS ARM64. Scoped access verified Docker Engine 29.10.1 on Linux ARM64. The managed sandbox denied direct socket access.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `python -m pytest -q -rs` | 0 | 168 passed, 0 failed, 3 real Docker tests skipped by default. |
| `python -m pytest -q tests/unit` and `python -m pytest -q tests/integration` | 0 | 148 unit tests and 20 integration tests passed. |
| `python -m pytest -q tests/unit/test_m4_incidents.py tests/integration/test_m4_api.py` | 0 | 43 M4 unit and API tests passed. |
| `SCHEMASHIELD_REAL_DOCKER=1 python -m pytest -q -s tests/e2e/test_m3_docker.py tests/e2e/test_m4_docker.py` | 0 | 3 real Docker tests passed in 22.64 s, including two preserved M3 cases and one full M4 lifecycle. |
| `docker --context desktop-linux container ls --all --filter name=schemashield-m3-` | 0 | No leftover validation containers. |
| `python -m ruff check .` and `python -m ruff format --check .` | 0 | All lint checks passed and 54 files were formatted. |
| Offline `uv lock --check` and `uv sync --check --locked --extra dev` | 0 | 40 locked packages and 39 installed packages checked. No lock changes. |
| `python -m schemashield.cli analyze payment-id-rename \| diff -u docs/m2-demo.json -` | 0 | Unchanged M2 diagnostic output. |
| `git diff --check`, preserved-file comparison, and `git check-ignore .schemashield/incidents.sqlite3` | 0 | Clean whitespace, preserved baseline fixtures and tests, and ignored runtime database. |
| `shasum -a 256 demo/consumer/adapter.py` | 0 | The tracked live adapter matched the M3 baseline before and after verification. |

The M4 JSON was extracted from the `M4_EVIDENCE=` line in the real pytest run. The disposable workspace's incident `a8bea41b-6c68-4e24-aaef-4bd2c915cee0` validated at version 5 and was explicitly approved at version 6. Apply used that approved version in a separate request. Rollback used applied version 7 and reached `ROLLED_BACK` at version 8. The reopened service returned the same audit sequences 1–10, from `DETECTED` through `ROLLED_BACK`. Separate rejected and stale-source incidents both refused apply with HTTP 409.

| Real isolated execution | Exit | Actual result |
| --- | ---: | --- |
| Baseline before incident creation | 0 | Five checks in 3,017 ms. v1 succeeded and the legacy adapter raised `KeyError("transaction_id")` against v2. |
| Persisted incident validation | 0 | Five checks in 3,038 ms. The receipt records the exact candidate and immutable test bundle. |
| Read-back of applied adapter bytes | 0 | Five checks in 3,065 ms. The applied bytes returned `{"transaction_id":"demo-001","amount":100}` against provider v2. |
| After rollback | 0 | Five checks in 3,053 ms. v1 worked and the original v2 failure was reproduced. |

Original and restored SHA-256 were `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The applied hash was `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe`. The real results and isolation settings are in [docs/m4-demo.json](docs/m4-demo.json).

Recovery tests forced actual child-process exits before replacement with a staged file, after replacement, and after validation started. Reopen reconciled those records as `ABORTED`, `COMPLETED`, and `INTERRUPTED`, respectively. Additional tests injected unknown file hashes into both apply and rollback recovery and verified `NEEDS_REVIEW` without replacement. Concurrent apply produced one completed mutation, and concurrent validation produced one runner invocation. Tests also established foreign-key and integrity constraints, attempt exhaustion after reopening, receipt and approval tamper rejection, stale source and both contract hashes, and localhost, Origin and session CSRF enforcement. Mocked validation outcomes in the unit and API suite used the recorded M3 transcript as a fixture. All M4 acceptance criteria passed.

## 2026-12-02 · M5 dashboard and reproducible demonstration

**Initial implementation.** The starting tree was clean on `main` at `076f8869d234893b97519306f60c902b19ac0c96`. Before editing, 168 default tests passed, the three real Docker tests passed in 23.15 s, Ruff passed, and the locked environment checked clean on Python 3.12.2. Scoped authorization enabled the Docker socket and the local browser tests. See the follow-up below for independent verification and the reproducibility fix.

FastAPI now serves a same-origin dashboard, local assets, configuration, and explicit verification of journaled applied or restored bytes. The demo launcher creates private, resumable fixture copies. The dashboard uses existing incident and session routes for lifecycle actions and the existing Docker harness for baseline and post-mutation checks. All evidence and errors are rendered as text under the dashboard CSP.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `python -m pytest -q -rs` | 0 | 175 passed, 0 failed, 5 opt-in tests skipped by default. |
| `python -m pytest -q tests/unit` and `python -m pytest -q tests/integration` | 0 | 153 unit and 22 integration tests passed. |
| `SCHEMASHIELD_BROWSER=1 SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_SCREENSHOT_DIR=docs python -m pytest -q tests/e2e` | 0 | 5 passed in 39.51 s. This includes three preserved Docker regressions, one browser lifecycle using real Docker, and one browser failure and escaping case using fixture outcomes. |
| `docker --context desktop-linux container ls --all --filter name=schemashield-m3-` | 0 | No leftover validation containers. |
| `python -m ruff check .` and `python -m ruff format --check .` | 0 | Lint passed and 60 files were formatted. |
| Offline `uv lock --check` and `uv sync --check --locked --extra dev` | 0 | 40 locked packages resolved and 39 installed packages checked. No dependency changes. |
| `python -m schemashield.cli analyze payment-id-rename \| diff -u docs/m2-demo.json -` | 0 | M2 diagnostic output unchanged. |
| `git diff --check`, baseline comparison, adapter SHA-256, and ignore check | 0 | Blueprint and fixtures preserved, tracked adapter unchanged, and demo runtime data ignored. |

The Chromium browser run verified loading and empty states, incident selection, actual stale-version refresh after HTTP 409, keyboard cancellation of a confirmation, approval without application, separate apply, real isolated verification, rollback, and a persisted 12-event timeline after restarting Uvicorn. The other browser case verified failure recovery, selection of a rejected incident, absence of invalid actions, and literal display of injected diff, log, and audit text. It used fixture validation results and direct test-only display data. The browser executable ran with Chromium sandboxing enabled.

The browser suite reused installed Playwright 1.62.0 and cached Chromium. An initial collection attempt with the complete external package path exited 2 because of a Starlette version conflict. Limiting the test import path to the existing Playwright packages resolved it. The first successful visual pass found a wrapping status badge and clipped scenario label. After those fixes, the final run captured [desktop](docs/m5-desktop.png), [validation](docs/m5-validation.png), [mobile](docs/m5-mobile.png), and [audit](docs/m5-audit.png) screenshots. The test checked horizontal overflow at widths of 1440 and 390 pixels. The captured incident recorded five passing checks in 3,115 ms and confirmed cleanup.

The tracked adapter SHA-256 before and after verification was `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The browser lifecycle changed only its disposable copy and restored its exact bytes. The documented launch and owner acceptance steps are in [README.md](README.md).

## 2026-12-02 · M5 browser testing reproducibility

**Status: resolved.** The project owner independently passed all 10 manual browser lifecycle steps at `61788cdf07e2e769108d03583fd9436cfe52cd54`. Apply and rollback succeeded, and rollback restored the original source SHA-256. Restarting with `--resume` preserved the incident at version 8 with all 12 audit events. The owner reported 175 default tests passed, five intentionally skipped, and all three opt-in Docker tests passed. Both browser tests failed during fixture setup at `tests/e2e/test_m5_browser.py:36` with `ModuleNotFoundError: No module named 'playwright'`. Ruff lint and format checks, dependency lock verification, adapter hash, container cleanup, and the clean working tree all checked out.

The original automated run imported Playwright from another checkout through a temporary `PYTHONPATH`. SchemaShield's `.venv` lacked the package because it had no project dependency declaration. This follow-up pins Playwright 1.62.0 in the optional `browser` extra. The new lock entries are Playwright, greenlet 3.5.6, and pyee 13.0.1. Existing resolutions are unchanged. Verified on macOS ARM64 with Python 3.12.2 and uv 0.11.23. Verification removed `PYTHONPATH` and confirmed the import resolved inside the project `.venv`.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `uv lock --python 3.12.2 --no-python-downloads --no-cache` and `uv sync --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache` | 0 | 43 packages resolved. The three browser packages installed into the project environment. |
| `PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers" .venv/bin/python -m playwright install --only-shell chromium` | 0 | Local headless Chromium 151.0.7922.34, Playwright revision 1234, and FFmpeg revision 1011 installed. |
| `.venv/bin/python -m pytest -q -rs` | 0 | 175 passed, five opt-ins skipped, zero failed in 2.36 s. |
| `docker --context desktop-linux build --platform linux/arm64 --file Dockerfile.validation --tag schemashield-validation:m3 .` | 0 | Rebuilt the trusted image from bundle `0f950754731ce15a52c37936925b546f753f6f88078491d1b4837cecfbd2f4b1`. Installed 38 dev and runtime packages. The browser extra is host-side only. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 .venv/bin/python -m pytest -q -rs tests/e2e` with the same browser path | 0 | Five passed, zero failed, zero skipped in 41.73 s. Three direct Docker tests, one sandboxed Chromium lifecycle test backed by real Docker, and one sandboxed Chromium test with simulated validation results. |
| `docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'` | 0 | Empty output after the suite. |
| `.venv/bin/python -m ruff check .` and `.venv/bin/python -m ruff format --check .` | 0 | Lint passed and all 60 files were formatted. |
| Offline `uv lock --check` and `uv sync --check --locked --extra dev --extra browser` | 0 | 43 locked packages resolved and 42 installed packages checked. No changes needed. |
| M2 diagnostic comparison, `git diff --check`, `git fsck --no-dangling`, `git check-ignore .schemashield/browsers`, and `shasum -a 256 demo/consumer/adapter.py` | 0 | M2 output matched. Git and whitespace checks passed. Browser files are ignored. The tracked adapter SHA-256 remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. |

The first setup downloads packages and browser files. The documented browser and Docker run was verified on Apple Silicon with Docker Desktop. The trusted image and current fixtures must have the same bundle identity. For new validation after rebuilding the image, use a fresh disposable demo. Earlier demos can still be resumed to inspect their recorded history. See [README.md](README.md) for the complete command sequence.

## 2026-12-02 · M6 evaluation, local inference, and release audit

**Status: verified locally.** Started from clean `main` at `d9308ceac900234c80b75b5c1f4e601a9cffdcee`. The owner accepted M1–M5, including all 180 distinct baseline tests, the 10 browser lifecycle steps, exact rollback, and persistence after restart. Before M6 edits the default suite reproduced 175 passes and five expected skips in 2.39 s. The real Docker and Chromium opt-in suite reproduced five passes in 40.78 s. M6 used Python 3.12.2, uv 0.11.23, macOS 26.7.3 ARM64, Docker 29.10.1 on Linux ARM64, and Chromium 151.0.7922.34.

M6 adds 28 labeled cases with 12 holdouts, a real Docker benchmark, a digest-pinned optional Ollama provider, and a checked-in CI workflow. The workflow fixes CLI validation receipt verification. Application, approval, journal, and Docker isolation regressions passed. The model can be enabled on the disposable dashboard and still requires explicit approval.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `python -m pytest -q -rs` | 0 | 194 passed and 5 opted out in 3.24 s. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 python -m pytest -q -rs tests/e2e` | 0 | 5 passed in 39.80 s with the project-local Chromium path. |
| Locked sync with the dev and browser extras in a disposable repository copy | 0 | 42 packages freshly installed. The lock/install check, 194 default tests in 3.33 s, and diagnostics-only benchmark passed there. |
| Trusted ARM64 Docker builds for the normal and holdout fixture | 0 | Both images built and each harness verified its separate bundle. |
| `python -m schemashield.cli benchmark --ollama` | 0 | 24/24 classifications and 24/24 exact localizations scored correctly. The unchanged adapter worked in 0/2 eligible v2 cases, compared with 2/2 deterministic and 2/2 model-proposed repairs validated in Docker. All model proposals matched the deterministic candidate bytes. |
| `python -m schemashield.cli benchmark` and a real model incident check in a disposable copy | 0 | Deterministic-only benchmark passed 2/2 Docker repairs. The model incident reached `AWAITING_APPROVAL` at version 5 after all five Docker checks. An attempt to apply without approval was refused and source was unchanged. |
| Policy scoring and workspace snapshots | 0 | 6/6 unsafe proposals rejected, 0/6 unsafe acceptances, 0/11 false repairs on compatible or unsupported inputs, 20/28 safe abstentions, and 0/28 changed workspaces. |
| Offline `uv lock --check` and `uv sync --check --locked --extra dev --extra browser` | 0 | 43 locked packages resolved, 42 installed packages checked, and no changes required. |
| `uv audit --locked --no-cache --no-python-downloads --output-format json` | 0 | 42 packages audited. Zero vulnerabilities and zero adverse statuses reported by the service. |
| `python -m ruff check .` and `python -m ruff format --check .` | 0 | Lint passed and 66 files were formatted. |
| CI YAML and shell syntax, M2 diagnostic comparison, Git integrity and whitespace | 0 | Local checks passed. Hosted GitHub CI has no run. |
| Docker container listing and source hash | 0 | No leftover validation containers. The tracked adapter remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. |

Genuine inference used the existing cached Qwen3 8B in Ollama 0.34.2 with cloud features disabled. The two successful calls took 6,800 ms and 1,424 ms and produced 24 tokens each. Early runs failed closed at the HTTP client’s default inactivity timeout during cold loading. One 30-second whole-call deadline now controls the request. The benchmark scores distinct classification facts and retains all raw pointers, including both messages in the composition case. Expected labels stayed fixed.

See [raw benchmark evidence](benchmarks/results-macos-arm64.json) and the [release report](RELEASE_REPORT.md) for the full results, exact verification commands, security findings, and limitations. Repository licensing and hosted CI remain open for any later publication.

## 2026-12-02 · H1 operator authorization

**Status: independently accepted with H1.1 at `a7cd50882a23ed54e9830032d584a08d425f683a`.** The starting tree was clean on `main` at `71b5e16154459d5ad4813b05c5946c1d02b29e73`. H1 adds a private per-launch operator credential, guest and operator session separation, and an operator gate for all workspace reads and mutations. A guest with valid CSRF can reach sign-in but cannot operate on incidents. Disposable mode is the default. Direct-checkout mutation requires `--direct-checkout`. Authentication, approval, application, and rollback retain distinct checks.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 206 passed and 5 opt-ins skipped in 3.02 s. |
| Focused API, authorization, dashboard and launcher pytest | 0 | 29 passed in 0.76 s. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -p no:cacheprovider tests/e2e` | 0 | Five passed in 42.68 s, including real authenticated Chromium with Docker. The second Chromium case exercised failure and escaping with fixture validation outcomes. |
| `python -m schemashield.cli benchmark` | 0 | 28 cases, 24/24 scored classification and localization matches, 0/2 legacy canonical outputs, 2/2 deterministic Docker repairs. Docker durations 3,531 ms and 3,301 ms. |
| `python -m schemashield.cli benchmark --ollama` | 0 | 2/2 deterministic and 2/2 genuine model Docker repairs. Both model candidates matched the deterministic digests. The model calls took 6,701 ms and 1,437 ms and reported 24 generated tokens each. |
| Ruff lint and format, `node --check`, and diagnostic comparison | 0 | Lint passed, 67 files already formatted, dashboard JavaScript parsed, M2 output matched the checked-in capture. |
| Offline `uv lock --check`, locked `uv sync --check` with dev and browser, and `uv pip check` | 0 | 43 locked packages, 42 checked in the existing environment, and compatible installed dependencies. |
| `docker --context desktop-linux container ls --all --filter name=schemashield-m3-` | 0 | Empty after the real tests and benchmarks. |
| Git integrity, whitespace, and `shasum -a 256 demo/consumer/adapter.py` | 0 | Adapter matched the baseline at `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. |

The first default run reached 202 passes, one failure, and five opt-in skips. The asset allowlist test expected an unauthenticated 404. The final test verifies the guest denial and retains the authenticated 404 assertion. The managed sandbox denied the direct Docker socket probe. Scoped execution reached Docker Engine 29.10.1 on Linux ARM64 and the existing Ollama 0.34.2 runtime and model. The baseline and holdout validation bundle inputs stayed unchanged, so H1 reused both cached trusted images and the existing Chromium installation. The H1 tests used temporary workspaces. The tracked adapter, project blueprints, and owner demos were preserved.

See the [H1 security record](docs/security/H1_OPERATOR_AUTHORIZATION.md) for exact commands, endpoint coverage, threat assumptions, and remaining limitations.

## 2026-12-02 · H1.1 graceful shutdown credential cleanup

**Status: independently accepted at `a7cd50882a23ed54e9830032d584a08d425f683a`.** Started from clean `main` at `677433d58f7c0f86f219813cbc8717dcc1dc7260`. The independent H1 review found S-01 resolved and made H1 acceptance conditional on credential cleanup after graceful `SIGTERM`.

Before editing production code, the real launcher subprocess suite exited 1 with one failure and three passes in 2.18 s. The `SIGTERM` subprocess logged completed application shutdown, exited by signal, and still had its credential file. Installed Uvicorn 0.55.0 restores and re-raises the signal after awaiting ASGI shutdown, bypassing the outer temporary-directory context. The launcher now closes its credential context during the FastAPI lifespan finalizer through an `ExitStack`. The same stack covers normal return and pre-lifespan exceptions and can be closed repeatedly. Existing signal handling and status codes are preserved.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 212 passed, five opt-ins skipped, 5.22 s. |
| Focused launcher, authorization, M4 API and M5 dashboard pytest | 0 | 35 passed in 3.02 s. The four real launcher cases passed. The unit cases covered repeated cleanup, normal server return, and a server exception before lifespan. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -p no:cacheprovider tests/e2e` | 0 | Five passed, none skipped, 41.18 s. One Chromium lifecycle used real Docker and one used fixture validation results. |
| Separate real launcher subprocess probe | 0 | `SIGINT` exited 0, `SIGTERM` exited by signal (subprocess return code `-15`), and an occupied port exited 3. Each removed the file and directory. Probe verified live `0600`/`0700` modes, account ownership, absence from process metadata and logs, and survival of all three incident databases and an unrelated sibling. |
| `.venv/bin/python -m schemashield.cli benchmark` | 0 | 28 cases, 24/24 scored classification and localization matches, 0/2 original canonical v2 outputs, 2/2 deterministic Docker repairs in 3,110 and 3,090 ms, 0/6 unsafe acceptances, and 0/28 changed workspaces. |
| `.venv/bin/python -m schemashield.cli benchmark --ollama` and direct JSON result checks | 0 | 2/2 paired deterministic and 2/2 genuine model Docker repairs. Ollama 0.34.2 proposed both cases in 5,817 and 1,426 ms at 24 tokens each. Both proposals matched deterministic candidate SHA-256 and passed all five harness checks in 3,313 and 3,203 ms. Both containers confirmed cleanup. |
| Ruff lint and format, `node --check`, and M2 diagnostic comparison | 0 | Ruff passed and all 69 files were formatted. Dashboard JavaScript parsed and diagnostic output matched byte-for-byte. |
| Offline lock check, locked sync check with dev and browser, and `uv pip check` | 0 | 43 locked packages and 42 installed packages verified. Installed dependencies were compatible. |
| Git integrity, baseline comparisons, and Docker container listing | 0 | Git integrity and whitespace passed. The five blueprint files, all 15 validation bundle inputs, and the trusted hint matched both prior commits. No leftover validation containers. |

Both signal tests resumed the same disposable demo and recovered the identical incident and audit events after old guest and operator sessions and the old launch credential were refused. The controlled incident-store startup failure returned 3, cleaned the credential path, and preserved the fixture that caused startup to fail. Live route checks verified `HEAD /openapi.json` responses of 401 with a guest pair, 403 with only an operator cookie, and 200 with the matching operator proof. The security record now documents that requirement.

Verification used macOS ARM64, Python 3.12.2, Uvicorn 0.55.0, Docker Engine 29.10.1, cached Chromium, and the existing cached `qwen3:8b` manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. The managed sandbox denied loopback bind and Docker socket access. Scoped execution ran the requested real checks. No installs, image builds, or model downloads were needed. The tracked adapter SHA-256 remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` and the trusted validation bundle SHA-256 remained `0f950754731ce15a52c37936925b546f753f6f88078491d1b4837cecfbd2f4b1`. The probes used disposable workspaces. An uncatchable stop such as `SIGKILL` can leave a private credential file. Restart still rejects the previous credential. [Reproduction commands](docs/security/H1_OPERATOR_AUTHORIZATION.md#reproduce-independently)

## 2026-12-02 · H2 diagnostic and workflow correctness

H2 started from clean `main` at independently accepted H1/H1.1 commit `a7cd50882a23ed54e9830032d584a08d425f683a`. Implemented and locally verified A-01 through A-05. The [H2 evidence record](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md) contains finding-specific reproductions, exact commands, protocol and bundle identities, and remaining limitations.

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| A-01 loader, comparator, diagnostic, provider and benchmark pytest | 0 | 61 passed after the fix. The pre-fix loader run had 8 failures and 37 passes. Installed OpenAPI validator 0.9.0 corroborated both example and all five deprecation fixtures. |
| A-02 comparator, diagnostic and benchmark pytest | 0 | 24 passed. Before correction, two new compatibility cases failed and 20 comparator cases passed. |
| A-03 AST, repair, benchmark and CLI pytest | 0 | 73 passed. Before correction, 9 regressions failed and 62 cases passed. Only the observed M2 evidence string changed. |
| A-04 incidents, API, authorization, contracts, repair and benchmark pytest | 0 | 150 passed. The pre-fix drift run failed all five new checks. The comment probe recorded analysis line 18 and proposal line 19. |
| A-05 focused validation, incidents, repair, dashboard and authorization pytest | 0 | 110 passed before adding the final receipt-substitution regressions. The two pre-fix baseline probes invoked their forbidden provider. The restored probe invoked candidate execution. |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 262 passed, five opt-ins skipped, 5.40 s. The restricted initial run had 259 passes and three loopback bind failures. Scoped execution passed all three real launcher cases. |
| Focused H1, launcher, M4 API and M5 dashboard pytest | 0 | 37 passed, 3.23 s. The real SIGINT and SIGTERM tests verified credential cleanup, credential rotation, and persistence on resume. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -s -p no:cacheprovider tests/e2e` | 0 | 5 passed with no skips in 35.12 s. Real Docker baseline passed four checks with its configured Ollama endpoint unreachable. Applied passed both v2 checks against actual bytes. Restored passed four checks and reproduced the expected v2 incompatibility against the original hash. Audit restart recovered 12 events. |
| Standalone benchmark with pre-H2 images | 1 | Both eligible candidates were refused before worker execution with `test bundle hash mismatch`, container exit 21, no test results, and confirmed cleanup. |
| Both pinned Docker builds | 0 | Rebuilt primary and holdout for Linux ARM64. The first network-disabled primary build exited 1 because the locked wheel installation step missed cache. Both builds passed on retry using the documented Dockerfile networking. Validation still uses network-disabled containers. |
| `.venv/bin/python -m schemashield.cli benchmark --diagnostics-only` and deterministic benchmark | 0 | Both covered 28 scenarios with 24/24 scored classification and localization matches. Real deterministic repair passed 2/2 in 3,097 and 3,106 ms. Original canonical v2 output was 0/2, unsafe acceptance 0/6, observed mutations 0/28. |
| `.venv/bin/python -m schemashield.cli benchmark --ollama` and direct JSON assertions | 0 | Both paired deterministic repairs and both genuine model repairs passed Docker. Cached pinned Qwen3 8B reported 24 generated tokens each in 5,859 and 1,422 ms. The model candidates matched deterministic hashes and passed all five checks in 3,340 and 3,254 ms. |
| Ruff, format, JavaScript syntax and diagnostic comparison | 0 | Ruff passed and 69 files were formatted. Node syntax passed and the CLI diagnostic matched the explicitly updated M2 capture. |
| Offline `uv lock --check`, locked `uv sync --check` with dev and browser, and `uv pip check` | 0 | 43 locked packages, 42 installed packages, and compatible dependencies. |
| Git baseline comparisons, integrity and whitespace | 0 | All five blueprint files, benchmark inputs and labels, lockfile, historical M3/M4 and M6 captures, and the tracked adapter matched their original bytes. |
| Docker cleanup | 0 | No remaining `schemashield-m3-` validation containers after all mode checks and benchmarks. |

The original adapter SHA-256 is `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The new primary trusted bundle digest is `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad`. The holdout digest is `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e`. The integrated build, test and benchmark command outputs were captured in the private verification records on the verification host. All execution used synthetic, disposable fixtures. H2 awaits independent acceptance.

## 2026-12-02 · H2.1 metadata and executable AST provenance

Started from clean `main` at `6167a3087460d35cdddfe379aa2d23270583108d`. The independent H2 review gave a conditional pass with A-02, A-04, and A-05 resolved. The two remaining A-01 and A-03 issues were fixed and locally verified. Independent H2 acceptance remains pending. [Counterexamples, implementation and reproduction](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h21-remediation)

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| Independent diagnostics probe before editing | 0 | Three malformed metadata fixtures loaded cleanly. Annotation-only and post-return reads both produced policy-eligible edits with identical compiled instructions, constants and names. |
| Expanded loader tests before correction | 1 | 22 failed and 49 passed, including corroboration of representative inputs with `openapi-spec-validator` 0.9.0. |
| Focused loader, comparison, provider, diagnostics and benchmark pytest after correction | 0 | 99 passed. This includes typed-reference, cycle, expansion and depth checks. |
| Expanded AST and planner tests before correction | 1 | 10 failed and 78 passed. |
| Final focused AST, repair, M2 diagnostics and benchmark pytest | 0 | 93 passed, including direct and compound exits, annotated target and RHS semantics, and the original line 18 repair. |
| Independent diagnostics probe after both fixes | 0 | All three malformed metadata fixtures were rejected with precise pointers. Both non-executing reads yielded `no_literal_match` and no proposal. Original repair remained eligible at line 18. |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 308 passed, five opt-in cases skipped, 5.64 s. |
| Focused H2 and H1 pytest | 0 | 250 H2 tests passed in 2.56 s. 37 H1 tests passed in 3.15 s, including real SIGINT and SIGTERM cleanup. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -s -p no:cacheprovider tests/e2e` | 0 | Five passed with zero skips in 35.31 s. The lifecycle recovered 12 audit events and independently confirmed baseline, applied and restored source checks. |
| `schemashield.cli benchmark` with diagnostics-only, deterministic and paired Ollama options | 0 | Each covered 28 scenarios and scored 24/24 classification and localization matches. The standalone deterministic Docker runs passed both repairs in 3,140 and 3,107 ms. |
| Direct benchmark JSON and receipt checks | 0 | Both real Ollama proposals reported 24 generated tokens and matched the deterministic digests. Inference took 5,839 and 1,415 ms. Real Docker checks passed 5/5 in 3,222 and 3,167 ms with confirmed cleanup. |
| Ruff, JavaScript syntax, offline uv and Git | 0 | Ruff passed and 70 files were formatted. Node parsed the dashboard. uv resolved 43 locked packages and checked 42 installed packages. Git integrity and whitespace checks passed. |
| M2 and original artifact integrity | 0 | Diagnostic M2 JSON matched byte for byte. All five blueprint files, benchmark inputs and labels, historical evidence, and tracked adapter matched their baselines. |
| Current validation images, bundle calculation and cleanup | 0 | Both H2 image IDs and separately recomputed bundle digests matched. The final Docker listing had zero validation containers. |

Verified on macOS ARM64 with Python 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Docker Engine 29.10.1 Linux ARM64, cached Chromium, and Ollama 0.34.2. The H2.1 rerun reused both existing trusted images and cached model weights. The adapter SHA-256 remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. Command output and raw verification JSON were captured in the private verification records on the verification host.

## 2026-12-02 · H2.2 conservative control-flow repair eligibility

Started from clean `main` at `6b9b172391aa619418edc9b31d3d82bbb4ab6ecf`. The independent H2.1 review resolved A-01, A-02, A-04 and A-05. It retained a conditional pass for A-03 because clearing response provenance at an unsupported predecessor allowed fresh assignments to qualify later unreachable reads. H2.2 keeps reachability independent of provenance and preserves uncertainty through later bindings. Independent H2 acceptance remains pending. [Details and exact commands](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h22-remediation)

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| Independent probes on H2.1 before editing | 0 | `try: return None` with `finally: pass` and `while True: continue` produced policy-verified edits at lines 22 and 20 and incidents in `PROPOSED`. Each edit retained the same compiled instructions, constants and names. |
| Initial focused tests on H2.1 | 1 | 20 failed and 136 passed after adding the initial permanent regressions. |
| Final focused AST, planner, incident, benchmark and M2 pytest | 0 | 161 passed. The added cases cover both counterexamples, other terminal and potentially continuing forms, and repeated response binding across an unresolved predecessor. |
| Independent probes after editing | 0 | Both original counterexamples returned `unresolved_reachability` and incidents in `NEEDS_REVIEW`. No candidate, validation attempt or mutation was recorded. The original and annotated RHS reads remained policy-eligible. |
| Default pytest, focused H2 and H1 pytest | 0 | 328 default passes and five opt-in skips in 5.77 s. 270 H2 passes in 2.73 s. 37 H1 passes in 3.14 s including real launcher signals. |
| Docker and Chromium opt-ins | 0 | Five passes, zero skips in 36.23 s. Real baseline, applied and restored modes passed and the incident audit recovered 12 events. |
| Diagnostics-only, deterministic and paired Ollama benchmarks | 0 | Each ran 28 cases with 24/24 classification and localization matches. All diagnostic payloads and scenario statuses matched H2.1. Both deterministic Docker repairs passed in 3,110 and 3,083 ms. |
| Direct Ollama JSON and validation checks | 0 | Both cached pinned proposals matched deterministic digests with 24 tokens each. Inference took 5,652 and 1,401 ms. Each candidate passed all five checks with confirmed cleanup in 3,230 and 3,215 ms. |
| Ruff, JavaScript, offline uv, Git, and M2 | 0 | Ruff passed and 70 files were formatted. Node parsed the dashboard. uv resolved 43 locked and checked 42 installed packages. Git whitespace and repository checks passed. The M2 capture matched byte-for-byte. |
| Adapter, blueprints, benchmark, and validation bundle checks | 0 | Preserved original adapter, all five blueprints, benchmark inputs and labels, and all trusted inputs. Primary and holdout digests and image IDs matched H2. Both images were reused and the final Docker container listing was empty. |

Verified on macOS ARM64 with Python 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Docker Engine 29.10.1 Linux ARM64, cached Chromium, and Ollama 0.34.2. The original tracked adapter hash remains `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The raw logs and before-and-after probes are with the private verification records.

## 2026-12-02 · H2.3 fail-closed statement and expression grammar

Started from clean `main` at `2496b0b56c4091ea35044fad6d48ebd2f5727027`. The independent H2.2 review resolved A-01, A-02, A-04 and A-05 and retained a conditional pass for A-03. Before editing the analyzer, both division probes reproduced `PROPOSED` at line 19 and passed candidate policy. The frozen tests first ran against the old analyzer with exit 1. H2.3 applies the same bounded evaluation rules to continuation and observed evidence. Both division probes now abstain before proposal generation. Independent H2 acceptance remains pending. [Frozen matrix and before-and-after evidence](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h23-remediation)

| Verification | Exit | Evidence |
| --- | ---: | --- |
| Focused AST, planner, incident, benchmark and M2 pytest | 0 | 188 passed in 2.40 s. Includes forged diagnostics and zero-call provider and runner checks. |
| Default pytest | 0 | 355 passed, 5 opt-in skips in 6.41 s. |
| Focused H2 and H1 pytest | 0 | 297 and 37 passed in 2.96 s and 3.16 s respectively. |
| Real Docker and Chromium opt-ins | 0 | 5 passed, zero skips in 36.78 s. Verified original, candidate, applied and restored evidence and 12 audit events after restart. |
| Diagnostics-only, deterministic and paired Ollama benchmarks | 0 | 28 cases each, with 24/24 classification, 24/24 localization, 0/6 unsafe acceptances and 0/28 workspace mutations. The real runs each validated both deterministic repairs. The paired run also produced two genuine cached-model repairs, each with 24 tokens and five passing Docker assertions. |
| CLI probes | 1 each, expected | Both commands returned `needs_review`. No candidate, attempt, inference, or mutation. |
| Snapshot, quality, environment and integrity checks | 0 | M2 snapshot matched byte for byte. Ruff lint and format checks passed for 70 Python files. Node syntax passed. Offline uv resolved 43 locked packages and checked 42 installed packages. Original adapter, five blueprints, benchmark inputs and labels, lockfile and both trusted bundle identities matched. Both cached images were reused and the validation container listing was empty. |

[Exact commands and artifact assertions](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h23-independent-verification)

## 2026-12-02 · H2.4 Boolean operand eligibility

Started from clean `main` at `89f7d90a1ec16d2d596ee2e1a1830bfd2f88678b`. The independent H2.3 review left only A-03 open. All three Boolean counterexamples reproduced one policy-verified candidate and one provider call before the fix. The CLI workflow also reached a mocked validation runner once per case. The extension to the frozen matrix exposed seven failures before editing production code. H2.4 checks the operand's node type before accepting its tracked payload path. After the correction all three cases abstain before candidate generation and source reinspection rejects a forged observed result. Independent H2 acceptance is pending. [Extended matrix and before-and-after evidence](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h24-boolean-operand-eligibility)

| Verification | Exit | Evidence |
| --- | ---: | --- |
| New focused cases on H2.3 before the change | 1 | 7 failed, 195 passed. |
| Focused AST, planner, incident, benchmark and M2 pytest | 0 | 204 passed in 3.28 s. |
| Default pytest | 0 | 371 passed, five opt-in skips in 6.24 s. |
| Focused H2 and H1 pytest | 0 | 313 and 37 passed in 3.49 s and 3.28 s respectively. |
| Real Docker and Chromium opt-ins | 0 | 5 passed in 35.68 s. The lifecycle restored the original bytes and recovered 12 audit events after restart. |
| Diagnostics-only and deterministic benchmark | 0 | 28 matching outcomes and 24 identical diagnostic payloads per mode. Classification and localization each scored 24/24, with 0/6 unsafe acceptances and 0/28 mutations. Both deterministic repairs passed the five Docker checks. |
| Snapshot, quality, offline environment and Git integrity | 0 | Byte-for-byte M2 match, Ruff checks across 70 Python files, Node syntax, offline uv resolution of 43 packages and compatibility of 42 installed packages, whitespace and Git integrity checks. |
| Adapter, trusted inputs and resources | 0 | Original adapter, five blueprints, benchmark inputs and labels, lockfile and harness inputs matched. Both bundle hashes recomputed exactly, the existing image IDs matched before and after, and no validation containers remained. |

Verification used Python 3.12.2, Ruff 0.17.6, Node 24.14.1, uv 0.11.23, Docker Engine 29.10.1 and cached Chromium. The paired genuine Ollama benchmark is deferred to independent H2 acceptance. [Exact commands](docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md#h24-independent-verification)

## 2026-12-03 · H3 AI provenance and benchmark integrity

Started from clean `main` at independently accepted H2.4 commit `804c44f35c6c47270f1258335c9c38d66cce1c15`. The baseline reproduced missing historical provider evidence, exit 0 with an unavailable requested model, lossy diagnostic scoring, candidate-coupled baseline observations, and proposal generation without token telemetry. Implemented and locally verified A-06 and B-01 through B-04. [Findings, exact commands and raw JSON assertions](docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md)

| Command or check | Exit | Actual result |
| --- | ---: | --- |
| Restricted preliminary default pytest at H2.4 | 1 | 368 passed, five opt-in skips, and three real launcher tests failed on loopback bind permissions. The scoped H3 default and H1 reruns passed those launcher tests. |
| Provenance increment focused pytest | 0 | 91 passed in 2.71 s across incidents, provenance, model, API, and dashboard checks. |
| Verdict increment focused pytest | 0 | 31 passed in 3.32 s, including exit-code and controlled failure tests. |
| Baseline and scoring increment focused pytest | 0 | 43 passed in 5.42 s, including independent baseline, scoring counterexamples, M2 and dashboard checks. Supplement frozen before scoring at SHA-256 `9ff4e353190c450db3a0b92d36171aa6703eb67b56c92ec7299c29e92c4d3cff`. |
| Model evidence increment focused pytest | 0 | 70 passed in 6.11 s after requiring positive telemetry and candidate binding. The installed Ollama probe returned HTTP 400 and 404 for two digest-addressed generation forms. |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 407 passed, five opt-ins skipped in 11.10 s. |
| Focused H3, H1, and H2 pytest | 0 | 52 H3 and model tests in 5.44 s, 37 H1 tests in 3.14 s, and 313 H2 tests in 3.30 s. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -s -p no:cacheprovider tests/e2e` | 0 | Five passed with zero skips in 36.01 s. Recovered all 12 lifecycle events after restart and verified that the historical deterministic provider remained visible with Ollama configured. |
| Diagnostics-only, deterministic, and paired Ollama benchmark commands | 0 each | Each ran 28 fixtures and matched 24/24 classification, 24/24 context, 13/13 observed localization and linkage, and 11/11 expected-empty localization. All six policy probes were rejected and zero fixture snapshots changed. |
| Independent JSON and receipt assertions | 0 | Both Docker modes measured the original adapter on 2/2 fixtures with 0/2 canonical v2 outputs. Both deterministic and both genuine Ollama candidates passed full five-check Docker validation and confirmed cleanup. Both model outcomes reported 82 prompt tokens and 24 generated tokens, with identical candidate digests to deterministic in both fixtures. |
| Real Ollama incident and restart | 0 | A disposable incident advanced through actual inference and validation to `AWAITING_APPROVAL`. Reopening SQLite with the deterministic provider yielded equal incident and audit evidence, including the Ollama manifest, telemetry, and candidate digest. |
| Requested Ollama comparison with controlled disconnected transport and real Docker | 3 expected | The deterministic and baseline modes passed, including 2/2 baseline observations. The model attempted 2/2 with zero successes. Overall verdict was incomplete. |
| `.venv/bin/python -m schemashield.cli benchmark --ollama --diagnostics-only` | 2 expected | Argument parser rejected the incompatible modes. |
| M2 CLI snapshot, Ruff lint and format, JavaScript syntax, offline uv, Git checks | 0 | M2 output matched byte-for-byte, Ruff lint passed and 75 files were already formatted, Node parsed the dashboard, and uv confirmed 43 locked and 42 installed packages. Git whitespace and repository integrity checks passed. |
| Original source, artifact integrity, and Docker cleanup | 0 | The original adapter, five blueprints, original benchmark inputs and labels, historical captures, lockfile, and trusted inputs matched. Both bundle identities recomputed and both existing image IDs matched before and after. The final validation container listing was empty. |

The paired run observed baseline Docker at 2,407 and 2,408 ms, deterministic Docker at 3,111 and 3,115 ms, Ollama inference at 5,701 and 1,436 ms, and Ollama Docker at 3,344 and 3,155 ms. The run used Python 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Docker Engine 29.10.1, cached Chromium, and cached `qwen3:8b` on Ollama 0.34.2. The raw schema-2 reports and logs were saved in the private verification records on the verification host. Hosted CI and independent H3 acceptance remain open.

## 2026-12-03 · H4 scoped security hardening

Started with clean `main` at independently accepted H3 commit `dea97209997df267bf105c0879b0b34e766618b6`. Reviewed S-02 through S-07 against the existing runtime, receipt, API and mutation paths. A preliminary real probe sent SIGKILL after Docker create and inspected the resulting disposable container in `created` state. It removed that container by the ID returned from the successful create. H4 adds durable recovery, schema-2 receipts, history pagination, evidence limits, anchored file checks and bounded operator errors. [Findings and exact reproduction commands](docs/security/H4_SCOPED_SECURITY_HARDENING.md)

| Command or check | Exit | Actual evidence |
| --- | ---: | --- |
| Preliminary H3 process probe | 0 | Child exit -9 and one created orphan. Probe removed its own object. |
| First H4 real crash and M3 Docker tests | 0 | 5 passed in 9.65 s. Created and running containers were removed, completed container was already absent. |
| Intermediate focused Docker runner, incident and H3 pytest | 0 | 91 passed in 7.44 s. The later request and recovery increment passed 107 in 7.61 s. |
| First integrated default and H2 pytest | 1 | Two M3 retry mocks still had historical receipt templates. Default had 456 passes and nine skips, H2 had 311 passes. Shared current mock transcript corrected the fixtures while keeping the retry assertions. |
| Final `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 460 passed, 9 opt-ins skipped in 13.91 s. |
| Focused H4, H1, H2 and H3 pytest | 0 each | 53 passed in 2.12 s, 37 in 3.49 s, 313 in 3.46 s, and 52 in 5.76 s respectively. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 … pytest -q -rs -s -p no:cacheprovider tests/e2e` | 0 | 9 passed in 40.04 s. Three real subprocess SIGKILL cases recovered `removed`, `removed`, `absent`. Each recorded FAILED/INTERRUPTED without receipt, approval or mutation. Chromium passed lifecycle, escaped evidence and history paging. |
| M2 comparison and schema-3 diagnostics and deterministic benchmarks | 0 each | M2 snapshot matched exactly. Both benchmark modes scored 24/24 classification and context, 13/13 observed localization and linkage, 11/11 expected-empty localization, 0/6 accepted unsafe proposals and 0/28 net fixture changes. |
| Controlled connection refusal with real Docker | 3 expected | 2/2 requested model cases had `runtime_unavailable`. Inference infrastructure failures 2, validation infrastructure failures 0. Independent baseline 2/2 and deterministic repair 2/2. The genuine paired inference run is deferred to independent H4 acceptance. |
| Direct assertions on captured reports and real lifecycle | 0 | Confirmed both recomputed trusted bundle digests, both inspected image IDs, 2/2 independent original baselines and 0/2 canonical v2 baseline outputs. Candidate validation took 3,134 and 3,128 ms and passed all five checks with confirmed cleanup. After rollback and restart the original SHA-256 matched. |
| Ruff, JavaScript syntax, offline uv and Git checks | 0 | Ruff passed for 82 Python files. Node parsed the dashboard. uv resolved 43 locked packages and checked 42 installed packages without changes. Git whitespace and integrity passed. |
| Original artifacts, images and Docker inventory | 0 | Preserved original adapter SHA-256 `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. Five blueprints, benchmark corpus and labels, frozen expectations, historical captures, trusted input files and lockfile matched. Both cached Linux ARM64 images matched before and after, as did the empty container inventories. |

The first M3 opt-in used its historical repository-root fixture and created an empty H4 validation lock in the repository runtime. The generated lock was removed after verifying its identity and acquiring it exclusively. The test now uses a disposable copy. H4 verification used only synthetic test resources and the documented browser cache. Raw final output is in the private verification records on the test host. H4 independent acceptance and any publication remain pending.

## 2026-12-03 · H4.1 strict receipts and dashboard progress

Started with clean `main` at `2ccde9258f1fb0fbc44bc0cac99116204135dbca`. Independent H4 review returned a conditional pass for duplicate object names in stored authorization receipts. It also identified a nonblocking loss of dashboard progress markers on long audit timelines. The H4.1 before probe accepted conflicting cleanup and mode fields after checksum recomputation. The post-change probe rejected both and accepted a canonical receipt. The separately reproduced Chromium defect showed zero completed markers after 21 newer verification events. Now the browser reads completion facts from the incident detail and keeps earlier audit pages available. [Implementation and exact reproduction commands](docs/security/H4_SCOPED_SECURITY_HARDENING.md#h41-strict-evidence-and-dashboard-progress)

| Command or check | Exit | Actual evidence |
| --- | ---: | --- |
| Focused receipt, incident, provenance and dashboard pytest | 0 | 121 passed in 4.39 s during implementation. |
| Final receipt and transition pytest | 0 | 56 passed in 1.91 s. Both transitions refused malformed and ambiguous receipts with recomputed fixture checksums. The adapter and mutation rows were preserved on refusal. Valid historical applied evidence retained exact rollback. |
| Focused H4, H1, H2 and H3 pytest | 0 each | 73 in 2.11 s, 37 in 3.38 s, 313 in 3.22 s, and 52 in 5.78 s. |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 480 passed, 10 opt-ins skipped in 14.12 s. |
| Docker and Chromium opt-ins | 0 | 10 passed in 43.85 s. The new Chromium test used mock validation transcripts for paging, legitimate rollback and restart. The existing real Docker and browser lifecycle verified actual validation and original bytes. Three real subprocess interruptions produced removed, removed and absent. |
| M2 comparison and diagnostics-only benchmark | 0 each | Identical M2 bytes. All 28 diagnostic outcomes matched H4. Classification and scoped context were 24/24, observed localization and linkage 13/13, and expected-empty localization 11/11. Unsafe acceptances 0/6 and fixture changes 0/28. |
| Ruff lint and format, Node syntax, offline uv, Git | 0 | 83 Python files verified. uv resolved 43 locked and checked 42 installed packages. Git integrity and whitespace passed. |
| Trust and cleanup checks | 0 | Both trusted bundle digests recomputed and both existing Linux ARM64 Docker image IDs matched. Docker inventories were empty before and after. Original adapter SHA-256 stayed `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The five blueprints, corpus and labels, frozen expectations, historical captures, lockfile, and trusted harness inputs matched their baselines. |

Fresh full deterministic and paired Ollama benchmarks are deferred to independent H4.1 review because provider and candidate generation behavior were outside this correction. The independent H4 genuine paired comparison remains historical evidence. Raw H4.1 command output is with the private verification records. Independent H4 acceptance remains pending.

## 2026-12-03 · H5.1 local release preparation

Started with clean `main` at `13d8e021faad964b24fd1c44659502d48afc4d43`. The independent H4.1 review accepted H4 and verified the paired Ollama benchmark. H5.1 updated the README, release/progress/decision records and CI only. The project brief, architecture blueprint, implementation plan, definition of done, and AGENTS instructions were preserved. [Scope, exact commands and sanitized evidence](docs/release/H5_RELEASE_READINESS.md)

| Command or check | Exit | Actual evidence |
| --- | ---: | --- |
| `git archive HEAD` and extraction to a private temporary directory | 0 | Used tracked files from H4.1. The checkout started without a runtime directory, source environment or browser cache. |
| `uv sync --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads` | 1 | The existing uv cache lacked the locked Playwright wheel. An earlier sandbox-only attempt could not initialize the external cache. |
| `uv sync --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache` | 0 | Fresh Python packages were fetched in the disposable checkout. Installed 42 distributions, including the editable project. |
| `uv lock --check --offline …`, `uv sync --check --offline …`, `uv pip check --offline …` | 0 each | 43 entries resolved, installed environment would make no changes, 42 package requirements checked. |
| `.venv/bin/python -m pytest -q -rs -p no:cacheprovider` | 0 | 480 passed, 10 opt-in skips in 16.91 s. |
| Focused payment, M2, launcher, authorization and H3 benchmark pytest | 0 | 44 passed in 9.74 s. Includes real loopback launcher and restart tests and synthetic benchmark verdict tests. |
| Direct disposable launcher and Docker baseline smoke probe | 1, then 0 | The first probe used an incorrect dashboard response field. With `repair_provider` checked, guest denial, sign-in, independent Docker baseline, original hash, graceful credential removal and cleanup of the smoke demo all passed. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 .venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/e2e` | 0 | 10 passed in 46.11 s, zero skips. Real lifecycle, exact rollback, three process interruption recoveries and sandboxed Chromium. Some browser tests use controlled validation evidence. |
| Ruff lint and format, Node syntax, M2 exact comparison | 0 each | Lint passed, 83 Python files already formatted, syntax clean, M2 JSON matched exactly. |
| Diagnostics-only and deterministic benchmark CLI | 0 each | Fresh schema-3 reports from the disposable H4.1 checkout. Across 28 cases, classification and context 24/24 each, observed localization and linkage 13/13 each, expected-empty localization 11/11, policy refusals 6/6, snapshot changes 0/28. Deterministic Docker independently covered 2/2 baselines, 0/2 canonical v2 outputs before repair, and 2/2 validated repairs at 3,104 and 3,106 ms. |
| Local workflow verification | 0 | YAML, four full-SHA pins, Bash syntax, embedded Python, actual lint and M2. Synthetic cases showed exits 0, 1 and 3 propagate, opt-in skips fail, and raw test output and failed benchmark payloads stay outside the artifact allowlist. |
| Docker inventory, bundle hashes and Git integrity | 0 each | Empty container inventories before and after, same two cached Linux ARM64 image IDs, accepted bundle digests and original adapter SHA-256. Blueprint and frozen evidence comparisons passed. |
| API OSV `POST /v1/querybatch` | 0 | 43 exact PyPI versions queried on 2026-12-03. No matches for the 42 lockfile distributions. Three records, two advisory families, for separate build pin setuptools 80.9.0. Local scoped Git history checks found an author metadata disclosure decision and historical temp paths, with no genuine secret found. |

The macOS verification reused cached Chromium and both trusted Docker images. The existing Qwen3 manifest hash matched the H4.1 evidence, and no inference or model download was repeated. The required hosted run, private repository setup, final license, and public release were deferred to separate owner authorization. Raw verification results stayed in private local temporary storage. [Hosted handoff](docs/release/H5_RELEASE_READINESS.md#owner-authorized-private-setup-and-release-gates)

## 2026-12-03 · H5.3A licensing and private transfer

Started with clean `main` at `6bef44507e7cda0d989277cf6e51364c7518725c` and no configured remotes. Added the owner-approved MIT license and third-party notice inventory. The copyright holder is BhargavNama. The owner authorized preserved history and metadata disclosure to the private target only. Public release and public email disclosure are pending.

| Check | Exit | Evidence |
| --- | ---: | --- |
| Git whitespace, integrity and frozen-path comparisons | 0 | Only licensing and release documentation changed. The five blueprints, implementation, tests, workflow, benchmark inputs and evidence, lockfile and trusted harness inputs matched the approved baseline. |
| Adapter SHA-256 | 0 | `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` |
| License, notice and documentation checks | 0 | Verified the holder and MIT clauses, 42 locked third-party versions plus setuptools 80.9.0, and local Markdown links. Implementation test runs remain H5.1 evidence. |
| `gh auth status --hostname github.com --active` | 1 | GitHub CLI 2.86.0 reported no authenticated account. Account verification and private setup are pending owner sign-in. |

Repository creation, Actions settings, and history transfer remain pending. No CI run was triggered by H5.3A. [Private setup and billing gates](docs/release/H5_RELEASE_READINESS.md#owner-authorized-private-setup-and-release-gates)

## 2026-12-03 · H5.3B.1 local workflow correction

Started with clean `main` at `920b7e26912409738d77a92afa15857c25d37368`. H5.3B's single dispatch received HTTP 422 at `.github/workflows/ci.yml:17:33`. GitHub reported zero runs and artifacts. The original job-level `env` referenced `runner.temp`, which GitHub exposes to step inputs but excludes from job-level `env`. YAML and shell syntax checks did not validate expression scope. A first runner step now initializes the Playwright cache path under `RUNNER_TEMP` and writes it to `GITHUB_ENV` for later steps.

| Check | Exit | Actual evidence |
| --- | ---: | --- |
| Official actionlint 1.7.12 ARM64 release SHA-256 verification | 0 | Archive matched the published digest `aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f`. Used a disposable directory. |
| actionlint on original workflow | 1 | Reported `context "runner" is not allowed here` at line 17. |
| actionlint on corrected workflow | 0 | No diagnostics. |
| YAML, Bash, embedded Python and CI evidence probes | 0 | Verified all original steps and settings apart from cache initialization, including four SHA pins, the five-file allowlist and 14-day retention. Simulated environment propagation with paths containing spaces, JUnit counts and redaction, opt-in skip failure, and benchmark exits 0, 1 and 3. Ruff, Node syntax and the M2 byte comparison also passed. |
| Real diagnostics-only benchmark | 0 | Schema 3, 28 scenarios. The implementation suite and hosted jobs were outside this local correction. |
| Git whitespace, object integrity and frozen paths | 0 | Product, tests, blueprints, adapter, lock, benchmark inputs and captures, and trusted validation inputs matched the baseline. |

The correction remains local. H5.3B.1 made no additional dispatch. R-01 still requires an explicitly approved transfer, a single successful run, and inspection of its retained evidence. [Workflow correction and hosted handoff](docs/release/H5_RELEASE_READINESS.md#h53b1-runner-context-correction)

## 2026-12-03 · H5.3B.3 hosted sandbox investigation and local correction

The authorized H5.3B.2 push created one private run at `039ff8f1376bd38c2806d5f4d820fb93b9a02d12`. The hosted job passed M2, both validation image builds, 480 default tests with 10 opt-in skips, the diagnostics benchmark, six Docker tests including three interruption cases, and Docker cleanup. Four browser setups errored with `No usable sandbox!` for `chrome-headless-shell`; the deterministic benchmark was skipped. Ubuntu 24.04's documented AppArmor user namespace restrictions are the leading hypothesis. The run lacks direct policy or denial evidence.

| Check | Exit | Evidence |
| --- | ---: | --- |
| Read-only artifact download and local ZIP verification | 0 | 9,675 bytes and matching published SHA-256. Inspected the four allowlisted JSON files and confirmed the hosted revision, Linux AMD64 images and both trusted bundles, test counts, and schema-3 diagnostics ratios. |
| actionlint 1.7.12 and local YAML, Bash, Python and workflow evidence checks | 0 | Original steps and five-file retention contract preserved. Verified placement and security invariants for the added steps. Ruff, Node, M2, JUnit summary redaction and skip enforcement, and benchmark exit forwarding passed. |
| Synthetic Linux smoke evidence | 0 | Four cases. Accepted the expected executable and filter evidence, and refused the wrong profile, disabled sandbox flags, and a renderer without a seccomp filter. This exercised the checks with fixtures. |
| Cached macOS Chromium and CDP probe | 1, 1, then 0 | Tool sandbox initially blocked Chromium. Outside it, Chromium launched with its sandbox requested, but CDP command-line introspection required an automation flag. The revised hosted smoke reads the Linux process command line directly. macOS confirmed sandbox-requested startup, page execution, and CDP browser and renderer IDs for shell 151.0.7922.34. |
| Existing Ubuntu environment availability | 0 | Docker inventory contained only the existing Debian-based validation images and hello-world. No suitable Ubuntu AppArmor test environment was available. |
| Preservation, whitespace and Git objects | 0 | Original adapter hash, five blueprints, implementation, lockfile, corpus, historical captures, tests and trusted validation inputs matched the baseline. |

The exact-path allowance is loaded only in the hosted runner. The local host's security settings were untouched. The scope ends at the local correction. R-01 and renewed authorization for another hosted run were pending at that checkpoint. [Hosted evidence and correction](docs/release/H5_RELEASE_READINESS.md#h53b3-chromium-sandbox-correction)

## 2026-12-03 · H5.4.1 release-tooling security remediation

Started on clean `main` at `170b6a5cfa4aac7bf4f03fbf57308f4f91730748`. Verified the private remote still pointed to that SHA. H5.4 independently corroborated the successful private hosted run for that revision. Its 20,410-byte five-file archive digest is `6339c493b99cb3333120a2b30ea86526ec4ff7fa7962fa4c26c35f7857f1f8a4`. H5.4 gave a conditional release pass pending the tooling and runtime security review.

| Final local verification | Exit | Observed result |
| --- | --- | --- |
| `uv --version`, `uv sync --locked --extra dev --extra browser --python 3.12.16`, `uv lock --check --offline`, `uv sync --check --offline --locked`, `uv pip check --offline` | 0 | Verified uv 0.13.12 and CPython 3.12.16 in a new archive checkout with no prior virtual environment. Resolved 42 lock records and installed 41 distributions. |
| Build primary and generated holdout with `docker build`; inspect both by ID using network-isolated `dpkg-query` and Python metadata | 0 | Both ARM64 images matched their recomputed trusted bundles and reported identical Debian/Python inventories. The system pip executable and module are absent. |
| `python -m pytest -q -rs` | 0 | 480 passed, 10 opt-in skips, 0 failures or errors in 24.93 s. |
| `SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 python -m pytest -q -rs tests/e2e` | 0 | 10 passed, 0 skips, failures or errors in 37.17 s. Includes three real crash-recovery cases, receipt/bundle rejection and sandboxed browser checks. |
| `python -m schemashield.cli analyze payment-id-rename` piped to `diff -u docs/m2-demo.json -` | 0 | M2 bytes matched exactly. |
| `python -m schemashield.cli benchmark --diagnostics-only` and `python -m schemashield.cli benchmark` | 0 / 0 | Both schema-3 reports passed 28 scenarios. 24/24 classification and change context, 13/13 observed localization and linkage, 11/11 expected-empty, 6/6 rejected unsafe probes and 0/28 net changes. Docker checked both baselines, recorded original canonical v2 output 0/2 and validated both repairs with image- and bundle-bound schema-2 evidence. |
| Real previous-image, persisted-receipt and rollback probes | 0 | Standalone stale-image repair CLI exited 1 with harness code 21 before adapter tests. The old receipts stayed readable. The pending approval and previously approved apply were refused under the new bundle. Rolling back the old applied incident restored the original bytes. |
| `ruff check .`, `ruff format --check .`, `node --check`, actionlint 1.7.12, YAML, `bash -n` and embedded Python compilation | 0 | 85 files formatted. The local runtime gate probe accepted the reviewed values and rejected old Engine, missing runc, foreign context and builder, prerelease BuildKit, and a socket override. |
| `docker container ls --all --filter name=schemashield-m3-`, `git diff --check`, `git fsck --full` and protected-file comparisons | 0 | No remaining validation containers. The tracked adapter SHA-256 remains `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The five blueprints, product implementation and tests, trusted harness and fixture corpus, and historical captures match the baseline. |

The only resolved dependency changes are Playwright `1.62.0 → 1.65.3` and removal of `pyee 13.0.1`. The lock revision moved to 5. OSV returned 162 raw Debian records across 73 source package queries and only the two known setuptools advisories across 42 PyPI version queries. The signed Noble AMD64 Docker package path is identified and its metadata verified. The transaction, runtime, sandbox, actual inventories and duration remain unverified on GitHub’s runner. Optional local inference is deferred with the installed Ollama 0.34.2 below the reviewed fix. [Versions, source evidence and hosted gate](docs/release/H5_RELEASE_READINESS.md#h541-release-tooling-security-remediation)

## 2026-12-14 · H5.4.1 checkpoint recovery and local verification

Recovered clean local `main` at `1a162af21365127d8c11f1f6bc7677b74044629f`, one unpublished commit beyond private remote `main`. The December 3 uv, Python, image, browser, CI and documentation remediation was already committed and its ignored evidence remained present. A read-only GitHub check confirmed remote SHA `170b6a5cfa4aac7bf4f03fbf57308f4f91730748` and a successful private run at that revision. The sandbox’s initial CLI authentication check failed. The authenticated host request succeeded. [Current component review, image IDs and hosted blocker](docs/release/H5_RELEASE_READINESS.md#december-14-checkpoint-and-hosted-gate)

The raw evidence and original local command paths are retained privately. The inherited `.venv` uses Python 3.12.2 and the default `uv` is 0.11.23. The recovery used a dedicated environment and cache. The Python installer also created a user-bin symlink. Its absence before setup and exact target were verified, and the link was removed.

| Executed check | Exit | Evidence |
| --- | ---: | --- |
| Release archive SHA-256, `uv --version`, locked sync with dev/browser extras, offline lock/sync check, `uv pip check` | 0 each | uv 0.13.15, Python 3.12.16. A second, fresh project-private environment installed all 41 distributions from the cache with `--locked --offline --no-python-downloads`. The only third-party lock record changed since December 3 was Playwright. |
| Two `docker buildx build --builder schemashield-h541-dec14 --platform linux/arm64 --load` builds and isolated by-ID inventories | 0 each | Both builds used BuildKit 0.35.2. Identical Debian/Python inventories, independent primary and holdout identities in `validation-images.json`. |
| `"$python" -m pytest -q -rs -p no:cacheprovider` | 1, then 0 | The sandbox blocked loopback binds in three launcher tests. The full rerun with loopback available passed **480**, with 10 opt-in skips in 24.61 s. See `default-local.xml`. |
| `PLAYWRIGHT_BROWSERS_PATH="$d/browsers" SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 "$python" -m pytest -q -rs tests/e2e` | 0 | **10 passed**, zero skips in 41.74 s. Includes real stale-bundle rejection, three crash windows, isolated approval/apply/rollback and sandboxed Chromium. Some browser presentation tests use controlled transcripts. See `opt-in.xml`. |
| `"$python" -m schemashield.cli benchmark --diagnostics-only` and `"$python" -m schemashield.cli benchmark` | 0 each | Each passed 28 cases. Classification/context 24/24, observed localization/linkage 13/13, expected-empty 11/11, unsafe acceptances 0/6 and changed fixtures 0/28. Docker measured 2/2 baselines, original canonical v2 outputs 0/2, validated repairs 2/2. Receipt image/bundle pairs matched the independent inventory. |
| `"$python" -m schemashield.cli analyze payment-id-rename` and `cmp docs/m2-demo.json "$d/m2.json"` | 0 each | Byte-identical M2 output. |
| `ruff check .`, `ruff format --check .`, `node --check src/schemashield/dashboard_assets/dashboard.js`, `"$d/actionlint" .github/workflows/ci.yml` | 0 each | Ruff 0.17.6 checked 85 formatted files. Node 24.14.1 parsed the dashboard. Checksum-verified actionlint 1.7.12 passed. Bash and embedded Python syntax also passed. A synthetic gate probe accepted the reviewed runtime set and refused six lower-version or prerelease cases. |
| OSV querybatch, signed Ubuntu InRelease, AMD64 package-index and four package checksum checks | 0 each | 160 raw Debian matches after refresh, down from 170 against the old inventory on the same day. The same three setuptools records were the only PyPI matches. Patched AMD64 package inputs were corroborated offline. |
| `git fsck --full`, `git diff --check`, protected-path comparison with `13d8e02`, adapter SHA-256 | 0 each | Git reported one pre-existing dangling tree. All five blueprints, product and tests, adapter, fixtures, harness, benchmarks, security records and historical captures match the accepted implementation. Adapter SHA-256 `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. |
| Remove task-owned Buildx builder and list matching containers and volumes | 0 | No remaining validation containers, temporary builder containers or matching builder volumes. Previous tagged images and release evidence were retained. |

The cached Qwen3 manifest matched its pinned SHA-256. Fresh inference was deferred on Ollama 0.34.2. No model download, push or hosted run occurred. At H5.4.1 the published Ubuntu image failed the revised runtime gate and hosted verification still required separate owner authorization.

## 2026-12-14 · H5.4.2 local preparation of hosted Docker provisioning

Started at clean `f98b10ecc8ed910754e7c920104968656294230f`, two commits ahead of `origin/main` at `170b6a5cfa4aac7bf4f03fbf57308f4f91730748`. Kept the H5.4.1 product, dependency and bundle baseline. The published runner image still reports Engine 28.0.4. The observed Desktop Engine 29.10.1, containerd 2.4.2 and embedded BuildKit 0.35.1 are below the hosted floors. [Versions, trust chain, procedure and remaining runner checks](docs/release/H5_RELEASE_READINESS.md#h542-runner-only-docker-provisioning)

| Executed check | Exit | Observed evidence |
| --- | ---: | --- |
| Isolated `gpgv --status-fd 1 --keyring /docker.gpg /InRelease` and signed-index, manifest and archive comparisons | 0 | Docker primary fingerprint matched. `Packages.gz` size and SHA-256 matched the signed release. The four local archive hashes and sizes matched their exact index entries. Extracted CE and containerd service units, runtime paths and dependency control fields. |
| Debian APT with verified Docker archives and synthetic Noble package status | 0 | The final source-disabled `apt-get --simulate … install` selected exactly four pinned AMD64 archives and zero removals. This used real APT and archive metadata with a simulated installed-package database. |
| Source-disabled APT installation of a dummy archive inside a network-isolated disposable Debian container | 100, then 0 | The first transport check found that `--no-download` did not acquire the explicitly supplied archive. The corrected invocation disabled APT sources and installed the local file successfully. No Docker package was installed in this probe. |
| `"$py" "$h542/probe_hosted_docker.py"` | 0 | Nine checks passed. Exercised pin integrity, real APT plan parsing, simulated upgrade ordering and reuse, checksum and transaction rejection, active workloads, competing processes, stale executables, alternate runtime paths, readiness timeout, old/prerelease version refusal, and bounded failure evidence. |
| `"$py" .github/scripts/hosted_docker.py` on macOS | 1 as expected | Platform guard exited before querying or modifying Docker. |
| `actionlint -shellcheck "$shellcheck" .github/workflows/ci.yml`, workflow YAML parsing, `bash -n`, embedded Python compilation | 0 each | Actionlint 1.7.12 with checksum-verified ShellCheck 0.11.0 passed. Tests, sandbox checks, and the four action pins and five-file artifact path list match the baseline. |
| Run the workflow inventory and embedded-bundle code with the local ARM64 socket and platform | 0 | Both existing image IDs, recomputed in-image bundles, and package inventories matched retained H5.4.1 data. No matching validation, inventory or builder containers or builder volumes remained. |
| Run the workflow evidence summarizer with retained JUnit and a simulated skip | 0 | Correct 490 default entries with 10 skips and ten opt-ins with zero skips. The synthetic opt-in skip was rejected. Counts are historical H5.4.1 runs. |
| `ruff check . .github/scripts/hosted_docker.py`, `ruff format --check . .github/scripts/hosted_docker.py`, Git whitespace, `git fsck --full` and protected-path comparison | 0 each | 86 Python files formatted. Only the pre-existing dangling tree was reported by Git. Product, blueprints, adapter, tests, fixtures, benchmark inputs and captures are byte-identical. Both trusted build contexts match H5.4.1. |

The probe, APT plan, dummy-archive result and ARM64 inventory are retained with the private verification records.

H5.4.2 ended with a locally prepared candidate and an outstanding hosted validation run. No push or hosted dispatch occurred in H5.4.2.

## 2026-12-14 · H5.4.3 hosted validation and H5.5 acceptance

The first push command was rejected locally before any remote update. The separately authorized corrected fast-forward triggered exactly one run at `5fef79afaea9f894b94bf64f9e2c8a48af6630ea`. The private hosted run succeeded on attempt 1 in 3m 04s overall, with a 3m 01s job. The runner provisioned the reviewed Docker runtime, built both AMD64 images, passed 480 default tests and all ten separate opt-ins, and passed both 28-case benchmarks. H5.5 independently accepted the technical candidate after checking GitHub metadata, the 23,819-byte archive, all five evidence files, the AMD64 inventories, and all four validation receipts. The raw successful APT transcript was not retained. [Hosted validation and independent acceptance](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)

## 2026-12-14 · H5.6 documentation synchronization

Updated the README, release report, readiness record and this log to reflect completed hosted validation, accepted source-checkout distribution, and accepted licensing. The local documentation-only commit descends from the exact hosted candidate. The hosted run and artifact identify the technical candidate SHA.

| Executed check | Exit | Evidence |
| --- | ---: | --- |
| Retained run, archive and benchmark assertions | 0 | Checked the exact SHA, attempt, timings, ZIP size and checksum, five evidence files, runtime versions, image inventory counts, test counts and benchmark metrics against the synchronized claims. |
| Complete diff, scoped documentation scan and protected-path comparison | 0 | Only the four Markdown files changed. The accepted source, adapter, five blueprints, workflow, lockfile, Dockerfile, trusted inputs, tests and historical captures were preserved. Earlier blocked or failed states remain historical. |
| `git diff --check` and `git fsck --full` | 0 each | No whitespace errors or integrity failures. Git reported the previously observed dangling tree. |
| Read-only GitHub repository and main-ref queries | 0 | Confirmed private visibility and remote `main` at the verified candidate. |

Publication and disclosure of personal Git metadata remain separate owner decisions.

## H5.7 sanitized source snapshot

Exported the 119 tracked files from the H5.6 documentation revision. Archive member, content and mode checks found no links, omitted paths or substituted content. Eight Markdown documents were adapted for publication and one provenance document was added. The other 111 files match the original blobs. The complete equivalence and privacy checks covered the unchanged tests, fixtures, historical captures, blueprints, workflow and validation inputs. Both recomputed trusted bundles matched hosted evidence. The local document link check passed, and the four screenshots showed only the synthetic demo and contained no text or EXIF metadata. The licensed source and pinned third-party notices were preserved. See [release provenance](RELEASE_PROVENANCE.md) for the private-to-snapshot evidence mapping.
