# H1 operator authorization

H1 addresses audit finding S-01 on baseline `71b5e16154459d5ad4813b05c5946c1d02b29e73`. A loopback client could previously bootstrap a CSRF session and then approve and apply a candidate. The approval was correctly bound to the candidate, receipt, and incident version, but the API accepted it without independently establishing operator authority.

## Threat model

The dashboard is a local, single-operator demonstration for synthetic fixtures. The relevant adversaries are untrusted web origins and local HTTP clients that can reach loopback but lack the private launch credential and operator session proof. The operating-system account running the service, its browser, the fixture workspace, and the Docker daemon are trusted. Root, a compromised account or Docker daemon, and hostile software that can read the credential file, browser state, or process memory are outside this boundary.

Run the dashboard directly on loopback using the launcher. It disables proxy-header trust and access logging. The API checks the peer, loopback Host, Origin when supplied, and browser Fetch Metadata. The dashboard remains same-origin with a restrictive CSP and text-only rendering. Plain HTTP is scoped to the loopback connection.

## Authorization architecture and lifecycle

1. Each launcher invocation generates a 256-bit random operator credential with Python `secrets`. The launcher writes it to an exclusive mode `0600` file inside a mode `0700` temporary directory. Startup prints the path. H1.1 removes the file and directory through ASGI lifespan shutdown for graceful `SIGINT` and `SIGTERM`. The launcher's resource context also handles server return and exceptions before lifespan starts.
2. `GET /session` issues a guest cookie and a guest CSRF proof. That pair can call the sign-in endpoint. It cannot access workspace evidence or incident operations.
3. `POST /session/authenticate` requires the guest cookie and `X-CSRF-Token` proof. The credential travels in `X-SchemaShield-Operator-Credential` on this request. The server checks its format and compares the SHA-256 digest in constant time. The launcher credential is generated separately from the server's 256-bit session-signing key.
4. A successful sign-in issues a fresh operator cookie and an operator-specific CSRF proof. Each proof is an HMAC with a separate purpose from the cookie signature. They are bound to the same random nonce, role, and Host including its port. Both cookies are HttpOnly and SameSite Strict. Cookie names include the port to avoid overwriting sessions when local instances run on different ports. Protected reads and writes require both the operator cookie and its proof. Guest bootstrap cannot recover the operator proof from the cookie.
5. The dashboard clears the password field when submitted and keeps the operator proof in page memory. Reloading the page requires signing in again. The **Refresh** button refreshes evidence using the current session. On a rejected operator request the dashboard drops its displayed workspace data and returns to sign-in.
6. Authentication establishes operator authority. Approval is a separate action bound to the candidate hash, receipt and incident version. Apply requires another explicit request using the version returned by approval. Verification and rollback retain their own state and version checks.
7. Restart rotates the credential and session key. Incident records, validation receipts, approvals, and the audit timeline remain in SQLite. Authentication secrets are ephemeral and have no storage fields in incident records. The dashboard and launcher keep them out of URLs, browser storage, application logs, and benchmark output. The credential file is outside the checkout and the durable demo directory.

## Endpoint protection matrix

All routes first pass the server-side local request boundary. Anything outside the explicit public GET list and sign-in route requires the operator cookie and matching `X-CSRF-Token`.

| Method and path | Access |
| --- | --- |
| `GET /`, `GET /dashboard/assets/dashboard.css`, `GET /dashboard/assets/dashboard.js` | Public loopback shell and fixed assets |
| `GET /health`, `GET /scenarios`, `GET /openapi.json` | Public loopback metadata |
| `HEAD /openapi.json` | Operator cookie and matching `X-CSRF-Token` proof |
| `GET /session` | Public loopback guest bootstrap |
| `POST /session/authenticate` | Guest cookie, guest CSRF proof, and launch credential |
| `GET /incidents`, `GET /incidents/{id}`, `GET /incidents/{id}/events` | Operator cookie and operator proof |
| `GET /dashboard/config` | Operator cookie and operator proof |
| `POST /incidents` | Operator cookie and proof |
| `POST /incidents/{id}/analyze`, `/propose`, `/validate` | Operator cookie and proof, plus applicable state and version checks |
| `POST /incidents/{id}/decision` | Operator cookie and proof, plus explicit approve or reject, candidate hash, version, and validation evidence |
| `POST /incidents/{id}/apply` | Operator cookie and proof, plus recorded approval, exact candidate, receipt, version, and fresh input checks |
| `POST /incidents/{id}/rollback`, `/verify` | Operator cookie and proof, plus state, version, and mutation evidence checks |
| `POST /demo/baseline` | Operator cookie and proof, disposable mode only |

Guest access to protected routes returns HTTP 401. A missing or mismatched session proof or a failed local request boundary returns HTTP 403. A bad credential with a valid guest session returns HTTP 401 without issuing an operator cookie. Authorization runs before the incident handler.

## Security test matrix

| Check | Evidence |
| --- | --- |
| Anonymous and valid guest CSRF requests | In-process API tests deny protected reads and incident creation. Baseline and validation runners see no guest calls. |
| Invalid credentials | In-process API rejects well-formed wrong values, missing values, duplicate headers, and non-ASCII values. |
| Guest with exact incident version and hash | An independent guest client is refused on analysis, proposal, validation, decision, apply, verification and rollback. Tests inspect the incident, runner call count and adapter bytes. |
| Cookie fixation and isolation | Client-chosen cookie rejected, fresh operator nonce on login, guest proof cannot unlock copied operator cookie, independently issued operator proofs cannot be interchanged. |
| Restart and durable history | In-process API rejects the old cookie and proof and the old launch credential. Real Chromium signs in after restart and sees 12 recovered audit events. |
| Host, Origin, CSRF, and rendering | In-process requests exercise invalid Host, mismatched or null Origin, cross-site Fetch Metadata and non-loopback peer. Tests reject stale session proofs. Chromium renders fixture-supplied untrusted evidence as text. |
| Approval, receipt and application | Existing test coverage for candidate and receipt binding remains. API and Chromium confirm the file is unchanged at approval. Separate apply requests replace only the approved candidate. |
| Real validation and rollback | Authorized Docker-backed Chromium lifecycle validates, approves, applies, verifies, rolls back byte-for-byte, verifies restored behavior and reopens history. The direct Docker lifecycle test independently checks those file bytes. |
| Credential exclusion | Launcher tests assert `0700`/`0600`, rotation, cleanup, path-only startup output and disabled access logging. API tests check logs and runtime files. Chromium checks the request URLs, password input clearing and empty Web Storage. |
| H1.1 shutdown cleanup | Actual launcher subprocesses verify private-file presence, cleanup on `SIGINT` and `SIGTERM`, occupied-port and incident-store startup failures, and incident and audit persistence after resume. A launcher unit test calls cleanup twice. Live `HEAD /openapi.json` checks exercise guest denial, missing proof, and operator access. |
| Direct checkout opt-in | Launcher tests exercise default fixture copy and explicit `--direct-checkout`. Bare ASGI application test verifies unauthorized access leaves the workspace uninitialized. |

## H1 verification results

Verified on 2026-12-02 on macOS ARM64 with Python 3.12.2, uv 0.11.23, Docker Engine 29.10.1 on Linux ARM64, cached Chromium, and Ollama 0.34.2. All listed final checks exited 0.

| Check | Actual result |
| --- | --- |
| Default suite | 206 passed and 5 opt-in cases skipped in 3.02 s |
| Focused authorization and existing API/dashboard tests | 29 passed in 0.76 s |
| Real Docker and Chromium suite | 5 passed, 0 skipped in 42.68 s. Three direct Docker cases, one Chromium lifecycle with real Docker, and one Chromium rendering case with fixture validation outcomes. |
| Deterministic benchmark | 28 cases, 24/24 classification and localization matches including expected-empty localization, 0/2 legacy canonical v2 outputs, and 2/2 Docker-validated repairs. Zero of six unsafe proposals allowed and zero of 28 fixture workspaces showed net changes. |
| Paired Ollama benchmark | 2/2 deterministic and 2/2 model Docker validations. Both model calls generated 24 reported tokens in 6,701 ms and 1,437 ms. Each candidate matched its deterministic SHA-256 and passed all five harness checks. |
| Lint, environment and Git | Ruff passed and 67 files were formatted. JavaScript syntax and M2 diagnostic comparison passed. uv resolved 43 locked packages, checked 42 installed packages, and reported compatible dependencies. Git integrity and whitespace checks passed. |
| Adapter and resource cleanup | Original tracked adapter SHA-256 matched the baseline. The validation container listing was empty after tests and benchmarks. |

The model rerun used the already cached `qwen3:8b` manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. The two eligible cases exercise the same repair shape. No new installs, image builds, or model downloads were needed. The H1 benchmark JSON was summarized locally. The historical M6 capture remains in the repository.

## H1.1 graceful shutdown remediation

The independent H1 review closed the operator authorization finding within the local threat model and left acceptance conditional on credential cleanup. On `677433d58f7c0f86f219813cbc8717dcc1dc7260`, Uvicorn 0.55.0 completed ASGI shutdown and then restored and re-raised `SIGTERM`. The launcher process exited by signal before its outer context could remove the credential. The subprocess regression reproduced the retained file on that commit.

The launcher now registers its own credential context with an `ExitStack` and closes that stack in the FastAPI lifespan finalizer. It enables lifespan explicitly so cleanup runs before Uvicorn returns from shutdown and re-raises the signal. A later close is a no-op, and the outer context covers server return and pre-lifespan failure. The resource belongs only to the credential launch. The demo workspace and SQLite history have independent lifetimes.

H1 and H1.1 were independently accepted at `a7cd50882a23ed54e9830032d584a08d425f683a`. See the [H1.1 verification record](../../PROGRESS.md#2026-12-02--h11-graceful-shutdown-credential-cleanup).

## Reproduce independently

Use the already-installed Python environment, cached Chromium, and trusted Docker images. Start Docker Desktop and use a cached local Ollama service with cloud features disabled for the optional inference check. H1 leaves the validation bundle and dependency inputs intact. Existing matching images can be reused. Follow the [README setup](../../README.md#validate-the-deterministic-repair-in-docker) and [benchmark image instructions](../../README.md#run-the-labeled-benchmark) if an image is missing or stale.

```sh
unset PYTHONPATH SCHEMASHIELD_BROWSER SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/integration/test_launcher_shutdown.py tests/integration/test_operator_authorization.py \
  tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers" \
  .venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/e2e
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
set -o pipefail
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
h1_evidence=$(mktemp -d)
.venv/bin/python -m schemashield.cli benchmark > "$h1_evidence/deterministic.json"
.venv/bin/python -m schemashield.cli benchmark --ollama > "$h1_evidence/ollama.json"
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
shasum -a 256 demo/consumer/adapter.py
git diff --check
git fsck --no-dangling
git status --short --branch
```

Read `metrics.local_model` and each eligible case's inference and Docker result in `ollama.json`. The benchmark exit code covers the deterministic gate. The tracked adapter SHA-256 should be `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` and the container listing should be empty.

Check the model results and compare the trusted inputs with both prior commits from the same shell:

```sh
.venv/bin/python - "$h1_evidence/ollama.json" <<'PY'
import json
import sys
from pathlib import Path
from subprocess import run

from schemashield._validation_bundle import BUNDLE_FILES, TEST_NAMES
from schemashield.local_model import MODEL_DIGEST
from schemashield.repair import HINT_PATH

report = json.loads(Path(sys.argv[1]).read_text())
model = report["metrics"]["local_model"]
assert model["inference_outcomes"] == {"proposed": 2}
validated = model["docker_validated_repairs"]
assert validated["numerator"] == validated["denominator"] == 2
cases = [case for case in report["cases"] if "ollama" in case]
assert len(cases) == 2
for case in cases:
    inference, = case["ollama"]["inference"]
    assert inference["status"] == "proposed" and inference["model_digest"] == MODEL_DIGEST
    assert inference["generated_tokens"] > 0
    proposal = case["ollama"]["attempts"][0]
    expected = case["deterministic"]["attempts"][0]["candidate"]["candidate_sha256"]
    result = proposal["validation"]
    assert proposal["candidate"]["candidate_sha256"] == result["candidate_sha256"] == expected
    assert result["status"] == "passed" and result["exit_code"] == 0
    assert result["cleanup_confirmed"]
    assert tuple(test["name"] for test in result["tests"]) == TEST_NAMES
    assert all(test["passed"] for test in result["tests"])

blueprints = ("AGENTS.md", "PROJECT_SPEC.md", "ARCHITECTURE.md",
              "IMPLEMENTATION_PLAN.md", "DEFINITION_OF_DONE.md")
for baseline in ("71b5e16154459d5ad4813b05c5946c1d02b29e73",
                 "677433d58f7c0f86f219813cbc8717dcc1dc7260"):
    run(["git", "diff", "--exit-code", baseline, "--",
         *blueprints, *BUNDLE_FILES, HINT_PATH], check=True)
PY
```

For manual browser acceptance, start `.venv/bin/python -m schemashield.demo_workspace --port 8000` from the checkout. Use a new disposable copy, read the credential from the file path shown, and sign in at `http://127.0.0.1:8000/`. Follow the [dashboard lifecycle](../../README.md#open-the-dashboard-in-a-disposable-workspace). To verify restart, resume only the ID created during your own verification and use the new credential. A separate client with only `GET /session` receives HTTP 401 on protected operations.

## Remaining limitations

- Authorization represents possession of the launch credential and session proof. The audit identifies `local-operator` as a role. Interactive approval still requires the separate dashboard action, and authorized API clients can submit that decision explicitly.
- Issued pairs are valid only within their launch. Server-side revocation of a copied valid cookie and proof during a running launch is outside H1. If a credential, cookie, or proof is exposed, restart the launcher. Uncatchable termination such as `SIGKILL` cannot run graceful cleanup and can leave a private old credential file. The next invocation rejects the old credential.
- Browser tabs at the same origin share a cookie jar. Signing in again in the same browser profile replaces that origin's operator cookie. Independent client profiles can have separate sessions. A page reload clears the in-memory proof.
- Docker is defense in depth. H1 relies on the existing trusted harness, image, and local Docker daemon. The remaining independent audit findings and release gates are tracked separately.
