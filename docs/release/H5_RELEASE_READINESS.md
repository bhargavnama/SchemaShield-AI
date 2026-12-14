# SchemaShield H5 release readiness

The synthetic, single-operator implementation is frozen at the independently accepted H4.1 baseline. H5.5 accepted the technical release candidate after independently checking the successful H5.4.3 run and retained evidence. H5.6 synchronizes documentation in a separate descendant. Hosted CI applies to the technical candidate. Public release requires the owner’s authorization. [Accepted hosted evidence](#h543-hosted-validation-and-h55-acceptance)

| Item | Disposition |
| --- | --- |
| R-01 · Hosted checks and retained evidence | Verified for `5fef79afaea9f894b94bf64f9e2c8a48af6630ea`. The private H5.4.3 run succeeded with the provisioned runtime. H5.5 independently verified the five-file artifact. [Verification record](#h543-hosted-validation-and-h55-acceptance) |
| R-02 · Distribution | Accepted for a source checkout with a locked uv editable install. Verified on macOS ARM64 and Ubuntu 24.04 AMD64 with CPython 3.12.16 and uv 0.13.15. Python 3.11 is declared compatibility. Standalone wheels, PyPI, installers, and published container images are outside the release scope. |
| R-03 · Licensing and publication | MIT licensing and the third-party notices were accepted. H5.3A recorded owner approval for private history transfer. Public visibility and disclosure of personal Git metadata require separate authorization. |

## Accepted implementation and evidence

| Review | Accepted commit |
| --- | --- |
| H4.1 · Scoped hardening, receipt integrity, and dashboard lifecycle | `13d8e021faad964b24fd1c44659502d48afc4d43` |
| H3 · AI provenance and benchmark integrity | `dea97209997df267bf105c0879b0b34e766618b6` |
| H2.4 · Diagnostic and repair correctness | `804c44f35c6c47270f1258335c9c38d66cce1c15` |
| H1.1 · Operator authorization and graceful shutdown | `a7cd50882a23ed54e9830032d584a08d425f683a` |
| Original audited M6 | `71b5e16154459d5ad4813b05c5946c1d02b29e73` |

H4 is independently accepted through H4.1. Its accepted run passed 480 default tests and all ten Docker and Chromium opt-ins. Three real Docker process interruptions recovered. The independently checked baseline, deterministic and genuine local Ollama evaluations covered the same two eligible synthetic fixtures. The original adapter produced the canonical v2 result 0/2 times over 2/2 independently verified baselines. Deterministic and Ollama repairs passed 2/2 each, with five Docker checks per candidate. The daemon reported positive generated tokens for both model proposals and the candidate bytes agreed 2/2. Both are literal-key migrations. The model comparison describes these two cases only. It was run locally with already cached weights and retained as historical evidence for H5.1.

The 28 scenarios include 16 core and 12 holdout cases. Classification and scoped change context each matched 24/24, observed localization and linkage each matched 13/13, and expected-empty localization matched 11/11. Four invalid inputs sit outside those diagnostic denominators. All six policy probes were rejected and all 28 fixture snapshots matched before and after. The benchmark never applies candidates. Exact adapter rollback and audit persistence were exercised separately in the lifecycle tests. [Frozen corpus](../../benchmarks/cases.json) · [Labels](../../benchmarks/labels.json) · [Scoped expectations](../../benchmarks/diagnostic_expectations.v1.json) · [Historical capture](../../benchmarks/results-macos-arm64.json) · [Release report](../../RELEASE_REPORT.md)

The comparator and AST analyzer handle a bounded OpenAPI subset and registered Python reads. Uncertain cases require review. The trusted hint binds the contract pair to an allowed key edit. Docker runs the immutable harness with no network, a non-root UID, a read-only root and candidate, dropped capabilities, and resource limits. Schema-2 receipts bind the candidate, test bundle, image and results. Sign-in and session proof precede protected API access. Approval authorizes only the recorded candidate and version. Apply and rollback use a durable mutation journal, and restart reconciles interrupted containers against recorded ownership. The threat model trusts the OS, filesystem owner, Docker daemon, images, and local SQLite store. The daemon-reported model manifest and generated token count provide local provenance within that trust boundary. [Authorization](../security/H1_OPERATOR_AUTHORIZATION.md) · [Repair scope](../security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md) · [AI evidence](../security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md) · [Receipts, journaling and recovery](../security/H4_SCOPED_SECURITY_HARDENING.md)

## R-01 · CI and artifact handoff

The amended workflow uses Ubuntu 24.04 x64, CPython 3.12.16, uv 0.13.15 and the locked dev and browser extras. Actions use full commit SHAs, checkouts omit persistent credentials, and the workflow requests only `contents: read`. It inspects the effective Docker runtime and provisions the verified Noble packages when the current stack misses the security floors. It checks the active runtime before any image build, then runs Ruff, Node syntax, an exact M2 comparison, default pytest, diagnostics, both trusted image builds, the sandboxed Chromium smoke check, all Docker and Chromium opt-ins, the deterministic benchmark, and Docker cleanup. See the hosted prerequisites and historical evidence below. [Hosted verification](#h543-hosted-validation-and-h55-acceptance)

The upload allowlist contains `environment.json`, `validation-images.json`, `tests.json`, `diagnostics.json`, and `deterministic.json`. Environment evidence records the checkout revision and tool and runner versions. Image metadata records IDs, platforms and bundle hashes. The test summary reduces transient JUnit XML to counts. An opt-in skip fails the job. Only successful benchmark reports enter the allowlist. Each comes from the fixed disposable corpus. Test logs, raw JUnit traces, SQLite, runtime directories, credentials, model content and browser caches stay outside the upload path. Retention is 14 days. Bash propagates command and pipeline failures. Upload after a failure may contain partial evidence. A successful workflow must have all five files. Hosted jobs run the deterministic provider only. [Workflow](../../.github/workflows/ci.yml) · [GitHub workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) · [Runner images](https://github.com/actions/runner-images) · [Artifact action](https://github.com/actions/upload-artifact/releases/tag/v7.0.2)

Local workflow checks parsed the YAML, checked the four action pins, ran Bash syntax and parsed embedded Python. The lint, Node and M2 commands ran locally. Synthetic step probes checked benchmark exit propagation for 0, 1 and 3, absence of uploadable reports after failure, and opt-in skip failure with counts retained. The test count probe verified that captured XML text stays out of the JSON. H5.4.3 subsequently exercised hosted provisioning, both AMD64 builds, Chromium configuration, and artifact retention. [Hosted checks](#h543-hosted-validation-and-h55-acceptance)

### H5.3B.1 runner context correction

GitHub rejected the single authorized dispatch on `920b7e26912409738d77a92afa15857c25d37368` with HTTP 422 at `.github/workflows/ci.yml:17:33`. No run or artifact was created. The job-level `env` expression used `runner.temp` outside its permitted context. The earlier checks validated YAML and shell syntax and simulated step behavior. They did not evaluate GitHub's expression context rules.

The first runner step now writes `PLAYWRIGHT_BROWSERS_PATH` to `$GITHUB_ENV` using the quoted `$RUNNER_TEMP` path. Subsequent steps receive the runner-local cache directory. Artifact paths continue using `runner.temp` in the upload step inputs, where that context is available. Official actionlint 1.7.12 reproduced the original context error (exit 1) and accepted the corrected workflow (exit 0). The local evidence checks also verified preservation of all original steps and settings apart from the browser cache initialization. [Context availability](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#context-availability) · [Environment files](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#setting-an-environment-variable) · [Actionlint v1.7.12](https://github.com/rhysd/actionlint/releases/tag/v1.7.12)

### H5.3B.3 Chromium sandbox correction

The H5.3B.2 push created one hosted job at `039ff8f1376bd38c2806d5f4d820fb93b9a02d12`. The job ran for 2m 14s and failed during Chromium setup. It passed M2, both trusted image builds and final Docker cleanup. The 480 default passes and 10 opt-in skips were followed by six real Docker passes, including all three interruption recovery cases, and four Chromium setup errors. The deterministic benchmark was skipped.

The partial archive is 9,675 bytes and its locally computed SHA-256 matched GitHub's `ccf25b0cfb0d23b3b142c07b7964a9440e6ac33569e029d889b1a60232439360`. Its four files contain the exact commit and Ubuntu 24.04.5 x64 environment, both Linux AMD64 image IDs and matching trusted bundle hashes, the test counts, and a passing 28-case schema-3 diagnostics report. Diagnostics matched 24/24 for classification and change context, 13/13 for observed localization and linkage, 11/11 for expected-empty localization, rejected 6/6 unsafe probes, and recorded 0/28 net fixture changes. `deterministic.json` is absent.

The failed executable was Playwright's `chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell`. It reported `No usable sandbox!` with the existing sandbox-enabled Playwright launch. Ubuntu 24.04's AppArmor restrictions on unprivileged user namespaces are consistent with the failure. The first run did not record the policy, sysctl values, or a denial event, so the precise kernel cause is unconfirmed. [Chromium AppArmor guidance](https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md) · [Ubuntu 24.04 security notes](https://documentation.ubuntu.com/release-notes/24.04/#unprivileged-user-namespace-restrictions)

CI still installs pinned Playwright's browser in runner temp. It copies the installed headless shell revision and its resources to a root-controlled, job-specific directory under `/opt`, refuses symlinks in the copy, and loads an AppArmor profile attached to that exact executable. The profile grants `userns` using AppArmor's `unconfined` profile mode. The exception permits this binary to use the namespaces needed by Chromium while preserving the runner's global restrictions. It does not separately confine Chromium through AppArmor. The browser stays non-root and Playwright still requests its own sandbox. A two-minute smoke step checks the loaded profile, running executable, command-line flags, active renderer seccomp filters, and a page evaluation. These observations cover specific controls and do not attest every sandbox layer. [Playwright headless shell behavior](https://playwright.dev/python/docs/browsers#chromium-headless-shell)

Actionlint, workflow evidence checks, and a cached macOS Chromium startup with browser and renderer process inspection passed locally. There was no suitable existing Ubuntu 24.04 test environment. AppArmor parsing and attachment, Linux process visibility and sandbox verification, the complete hosted opt-in suite, and the deterministic benchmark require the next explicitly authorized run. The five-file artifact contract and retention are preserved.

## Historical H5.1 clean-checkout verification and local results

On 2026-12-03, a fresh private temp directory received `git archive` of the accepted implementation SHA. It started with no `.venv`, runtime database, browser cache or owner workspace. The offline sync could not find the Playwright wheel. A fresh locked sync fetched the required packages from PyPI and installed 42 distributions, including SchemaShield editable. Offline lock, environment and installed requirements checks then succeeded. Chromium headless shell revision 1234 was reused from the existing browser cache. Docker Desktop reused the two already built and matching Linux ARM64 images. The verification host was macOS 26.7.3 ARM64 with CPython 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Playwright 1.62.0 and Docker Engine 29.10.1. Linux was the container platform only. No H5.1 inference run was needed.

| Check | Exit | Observed result |
| --- | ---: | --- |
| Full default pytest | 0 | 480 passed, 10 opt-in skips, 16.91 s. |
| Focused integration, authorization, launcher, and benchmark tests | 0 | 44 passed, 9.74 s. Includes actual loopback launcher, credential removal and resume, plus synthetic benchmark unit checks. |
| Dashboard launch smoke from the checkout root | 0 | Loaded the shell, checked guest denial, signed in with the private launch credential, reproduced the baseline in Docker, verified the original hash, stopped with SIGINT, and removed the credential and smoke workspace. |
| All Docker and Chromium opt-ins | 0 | 10 passed, zero skips, 46.11 s. Three real Docker interruption regressions and real isolated lifecycle, byte rollback and restart passed. Browser cases also use controlled validation outcomes for selected UI paths. |
| Ruff lint and format, Node parse | 0 each | Lint passed, 83 Python files formatted, JavaScript parsed. |
| Offline lock, sync check and package consistency | 0 each | 43 locked entries resolved, 42 installed distributions checked. |
| M2 diagnostic bytes | 0 | Exact match against the historical snapshot. |
| Diagnostics-only benchmark | 0 | Schema 3, 28 disposable scenarios and the accepted diagnostic and policy denominators above. Docker baseline and repair outcomes were outside this mode. |
| Deterministic Docker benchmark | 0 | Schema 3, 28 scenarios, baseline coverage 2/2, canonical v2 baseline 0/2, repairs 2/2, zero fixture changes, zero infrastructure failures. Candidate checks took 3,104 and 3,106 ms on this run. |
| Docker inventory, image and bundle checks | 0 | Empty container inventories before and after. Both cached image IDs unchanged and trusted digests recomputed. |
| Git and preservation checks | 0 | Baseline ancestry, whitespace and object integrity passed. Blueprints, benchmarks, historical evidence, fixture inputs and lock remained byte-identical. |

Baseline product inputs were run at `13d8e021faad964b24fd1c44659502d48afc4d43`. Fresh raw test and benchmark output remains in local temporary storage. The table records the sanitized results and environment. The release changes modify workflow configuration and prose.

| Trusted input | SHA-256 or local image ID |
| --- | --- |
| Original adapter | `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d` |
| Primary bundle | `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` |
| Holdout bundle | `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e` |
| Primary cached image | `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` |
| Holdout cached image | `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07` |

### Reproduce H5.1 from its original checkout

This historical procedure requires access to the retained private revision. For the source snapshot, use the [current setup](../../README.md#setup) and [snapshot provenance](../../RELEASE_PROVENANCE.md).

From the repository root on the verified macOS platform, create a fresh checkout and use an existing Chromium cache if available.

```sh
set -o pipefail
clean=$(mktemp -d)
evidence=$(mktemp -d)
browser_cache="$PWD/.schemashield/browsers"
git archive 13d8e021faad964b24fd1c44659502d48afc4d43 | tar -x -C "$clean"
cd "$clean"
uv sync --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
source .venv/bin/activate
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1
export PLAYWRIGHT_BROWSERS_PATH="$browser_cache"
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
python -m pytest -q -rs -p no:cacheprovider
python -m pytest -q -rs -p no:cacheprovider tests/integration/test_payment_integration.py \
  tests/integration/test_m2_diagnostics.py tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/unit/test_h3_benchmark.py
python -m ruff check --no-cache .
python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
python -m schemashield.cli benchmark --diagnostics-only > "$evidence/diagnostics.json"
```

If the browser cache is missing, set `PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"` and run `python -m playwright install --only-shell chromium`. Inspect the two images and use the linked build commands for any missing or stale image.

```sh
docker --context desktop-linux version --format '{{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}'
docker --context desktop-linux container ls -a --no-trunc --quiet > "$evidence/docker-before"
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$evidence/images-before"
holdout=$(python -m schemashield.cli prepare-benchmark-holdout)
python - "$holdout" <<'PY'
from pathlib import Path
import sys
from schemashield._validation_bundle import bundle_sha256

for root in (Path.cwd(), Path(sys.argv[1])):
    print(bundle_sha256(root))
PY
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 python -m pytest -q -rs -p no:cacheprovider tests/e2e
python -m schemashield.cli benchmark > "$evidence/deterministic.json"
docker --context desktop-linux container ls -a --no-trunc --quiet > "$evidence/docker-after"
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout > "$evidence/images-after"
diff -u "$evidence/docker-before" "$evidence/docker-after"
diff -u "$evidence/images-before" "$evidence/images-after"
shasum -a 256 demo/consumer/adapter.py
```

From the Git checkout, run `git diff --check 13d8e02 HEAD`, `git fsck --full --no-dangling` and `git status --short --branch`. Compare the accepted baseline to the preparation commit with `git diff --name-only 13d8e02 HEAD`. [Primary image build](../../README.md#validate-the-deterministic-repair-in-docker) · [Holdout image build](../../README.md#run-the-labeled-benchmark) · [Historical model reproduction](../security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md#reproduce-independently)

## Portfolio demonstration

1. Start Docker Desktop with a matching primary image. From a pristine checkout, activate the locked environment and run `python -m schemashield.demo_workspace --port 8000`. Open the printed loopback URL and copy the credential from the printed private file into the sign-in field. The demo ID identifies the disposable fixture and database.
2. Select **Check baseline**. Show that v1 returns the canonical payment and v2 fails on `transaction_id`, even though both provider contracts validate.
3. Create the `payment-id-rename` incident and select **Analyze drift**. Show the response-key change, the linked AST read, and the trusted hint. Generate the candidate and run Docker validation. Open both the diff and the receipt.
4. Approve the exact candidate, then separately apply it. Select **Verify integration** and show the canonical v2 result. Roll back, verify the restored result and show that the original hash returned. Use the audit to connect the actions.
5. Stop with Ctrl+C. If demonstrating persistence, resume using the printed demo ID and sign in with the new credential. After cleanup completes and audit evidence is no longer needed, remove only that disposable demo directory.

The deterministic proposal makes this script reproducible without a model. To show historical model participation, use the paired evidence above. A future owner-controlled recording may use `--provider ollama` with the existing cached model and the same separate approvals. Keep credential values and terminal paths out of the frame. The checked-in screenshots are historical pre-H1 captures. [Detailed dashboard walkthrough](../../README.md#open-the-dashboard-in-a-disposable-workspace)

## R-02 · Packaging scope

The project's setuptools metadata explicitly declares Python packages and provider contract JSON. The current application reads dashboard files adjacent to the module and uses the tracked checkout for the harness, fixtures, benchmark and launcher. The project uses Python module invocations and declares no console scripts. The lock contains an editable project, and the clean installation exercised that path. A standalone wheel was outside the declared scope, so wheel contents, installation, resource completeness and entry points were not release-tested. Keep release instructions source-first. [Packaging metadata](../../pyproject.toml) · [Setup](../../README.md#setup)

## R-03 · Draft licensing and notice inventory

The first release consists of project source, fixture data, tests, documentation and selected synthetic evidence. The lockfile references Python packages by version and hash. Git tracks configuration for obtaining or building additional components. The package wheels, image layers, browser binaries, local model weights and caches are installed or built separately.

The locked Python inventory below uses the exact installed wheel `METADATA` and shipped license files where available. Colorama is a Windows-only pytest dependency and was checked against its tagged upstream license. Setuptools is the separately pinned build backend, outside the project lock. The table records declarations and evidence, with no project-license determination.

| Declared terms | Component and locked version |
| --- | --- |
| MIT | annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, attrs 26.1.0, FastAPI 0.165.0, h11 0.16.0, iniconfig 2.3.1, jsonschema 4.26.0, jsonschema-specifications 2025.9.1, pluggy 1.7.0, Pydantic 2.14.4, pydantic-core 2.50.5, pydantic-settings 2.16.3, pyee 13.0.1, pytest 9.2.0, PyYAML 6.0.4, referencing 0.37.0, rfc3339-validator 0.1.4, rpds-py 2026.9.1, Ruff 0.17.6, six 1.17.0, typing-inspection 0.4.5 |
| BSD-2-Clause | lazy-object-proxy 1.13.0, Pygments 2.21.0 |
| BSD-3-Clause | Click 8.5.1, Colorama 0.4.6, httpcore 1.0.9, HTTPX 0.29.0, idna 3.20, openapi-schema-validator 0.9.0, python-dotenv 1.2.4, Starlette 1.10.0, Uvicorn 0.55.0 |
| Apache-2.0 | jsonschema-path 0.5.0, openapi-spec-validator 0.9.0, opentelemetry-api 1.45.3, pathable 0.6.0, Playwright 1.62.0 |
| Apache-2.0 OR BSD-2-Clause | packaging 26.4 |
| MIT AND PSF-2.0 | greenlet 3.5.6 |
| PSF-2.0 | typing-extensions 4.16.0 |
| MPL-2.0 | certifi 2026.11.20 |
| MIT · separate build dependency | setuptools 80.9.0 |

[Colorama tagged license](https://github.com/tartley/colorama/blob/0.4.6/LICENSE.txt) · [Setuptools tagged license](https://raw.githubusercontent.com/pypa/setuptools/v80.9.0/LICENSE)

| Area | Draft notice evidence |
| --- | --- |
| Dashboard | Tracked HTML, CSS, and vanilla JS use local assets and system fonts. FastAPI's Swagger UI and ReDoc are disabled. No package manifest, CDN scripts, downloaded fonts, or vendored web dependencies were found. |
| Python wheels | Use installed license files when reviewing redistribution. In particular preserve openapi-spec-validator's supplied NOTICE where applicable, check certifi's MPL terms, and inspect vendored notices for binary or composite packages if distributing them. |
| Validation image | The Dockerfile references digest-pinned uv 0.11.23 and CPython 3.12.12 slim Bookworm. uv is MIT or Apache-2.0. CPython has PSF and bundled notices. Debian packages have individual licenses and copyright metadata. The image installs the locked dev subset and copies the fixed project inputs. Full image redistribution would need a layer and package notice inventory. |
| Test and CI tools | Playwright declares Apache-2.0 and ships driver LICENSE, NOTICE, and ThirdPartyNotices. Its driver NOTICE credits code derived from Puppeteer. Chromium has its own license and bundled notices. Node.js is a separately installed syntax-check tool with its own license and bundled notices. The pinned CI actions execute on GitHub and are referenced by SHA. Docker Desktop is separately obtained under Docker's terms. |
| Ollama and Qwen | Ollama 0.34.2 is an optional local runtime with an MIT upstream license. The independently observed manifest is `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` for `qwen3:8b`, Q4_K_M. H5.1 recomputed the local cached manifest hash without reading weights. The Ollama registry lists that digest prefix and Apache-2.0. Qwen's upstream model card declares Apache-2.0. The runtime and weights are separately installed. |
| Tracked source, screenshots and data | Fixtures, diagnostic captures and screenshots describe synthetic payments. No copied snippet or external visual was identified by repository inspection. The owner still needs to confirm authorship, rights to any adapted material, and whether source, docs, screenshots and fixtures share a single license. |

[uv license](https://github.com/astral-sh/uv/blob/main/docs/reference/policies/license.md) · [CPython license](https://docs.python.org/3/license.html) · [Debian license information](https://www.debian.org/legal/licenses/) · [Playwright license](https://github.com/microsoft/playwright-python/blob/main/LICENSE) · [Chromium license](https://chromium.googlesource.com/chromium/src/+/main/LICENSE) · [Node.js license](https://github.com/nodejs/node/blob/main/LICENSE) · [Docker terms](https://www.docker.com/legal/docker-subscription-service-agreement/) · [Ollama license](https://github.com/ollama/ollama/blob/main/LICENSE) · [Ollama model](https://ollama.com/library/qwen3:8b) · [Qwen upstream](https://huggingface.co/Qwen/Qwen3-8B)

### Owner decision brief

| Option | Practical difference for a portfolio repository |
| --- | --- |
| MIT | Short permissive text. Allows reuse and redistribution and requires retention of the copyright and permission notice in copies or substantial portions. Its text contains no express patent grant. |
| Apache-2.0 | Permissive with an express contributor patent grant and patent-litigation termination terms. Redistribution has more detailed conditions, including license text, modification notices and applicable upstream NOTICE attribution. |
| Review-only access pending a decision | Keep access private or expressly limited while ownership and licensing are settled. Public visibility and permission to reuse are separate decisions. |

H5.3A records BhargavNama as the confirmed copyright holder and MIT as the approved source license. The project license and third-party notices are checked in. Public release remains a separate owner decision. [Project license](../../LICENSE) · [Third-party notices](../../THIRD_PARTY_NOTICES.md) [MIT text](https://opensource.org/license/mit) · [Apache-2.0 text](https://www.apache.org/licenses/LICENSE-2.0) · [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

## Repository hygiene

The accepted tree contained 114 tracked files. A local review walked all reachable refs, including local snapshots, and inspected 17 unique commit objects, 449 reachable objects and 287 blobs. It checked common token and private-key patterns, quoted credential assignments, email-like values, absolute paths, provenance markers, binary sizes and runtime-file signatures. No genuine secret was found in that scoped check. No tracked SQLite, weights, virtualenv, browser or Docker cache, private keys, or runtime logs were identified. Only the four intended M5 PNGs were identified as binaries. Each is below 250 KiB. PNG chunk inspection found only image data and headers. The test-source email-like values are synthetic fixtures.

Host-specific evidence locations remain with the private engineering records. Historical commands that reference old commits require the private history, which contains personal author and committer metadata. The owner authorized disclosure of that identity and the historical paths to the approved private repository. Any public disclosure requires separate authorization. Source files, synthetic fixtures and the historical captures are publication candidates once rights and evidence are approved. Keep local runtime, private working notes, owner databases, credentials and caches outside the shared repository. The original history is retained privately. [Snapshot provenance](../../RELEASE_PROVENANCE.md)

`git check-ignore` confirmed coverage for documented runtime, browser cache, dotenv, virtualenv, uv-cache, bytecode and distribution paths. The documented commands route generated material under ignored runtime directories or a private temp directory. Arbitrary file names redirected into the checkout still require review before staging. [Ignore rules](../../.gitignore) · [Validation build context allowlist](../../Dockerfile.validation.dockerignore)

## Dependency advisory review

On 2026-12-03 the OSV batch API received 42 locked PyPI name/version pairs and the one explicit build-backend pin. No repository source, credentials, or runtime evidence was transmitted. It returned no exact-version matches for those 42 locked distributions and three records for setuptools 80.9.0, representing two advisory families. [OSV batch API](https://google.github.io/osv.dev/post-v1-querybatch/)

| Advisory | Relevance and proposed correction |
| --- | --- |
| CVE-2026-59890, GHSA-h35f-9h28-mq5c and PYSEC-2026-3447 | Moderate macOS source-distribution manifest exclusion issue, fixed in 83.0.0. The verified Mac setup built a local editable install from trusted files. Producing public sdists would require revalidation with a fixed backend and archive inspection. [Reviewed advisory](https://github.com/advisories/GHSA-h35f-9h28-mq5c) |
| GHSA-xmj3-9gf7-h52w | Low severity, legacy wheel installation on Windows, fixed in 84.1.0. The supported workflow uses uv editable installation on macOS and plans Linux CI. A scoped follow-up may evaluate updating the build pin to a version addressing both advisories, then rebuild and retest both trusted bundles because `pyproject.toml` participates in their digests. [Reviewed advisory](https://github.com/advisories/GHSA-xmj3-9gf7-h52w) |

The findings concern the build-only pin and those packaging paths. This phase preserved it and the trusted validation inputs. The scoped advisory lookup does not cover CPython patch releases, Debian layers, Docker Desktop, browser binaries, Node.js, CI action internals, Ollama, model artifacts, or nested vendored components. A separate platform and image advisory review is still open. The absence of OSV matches for the lock is a point-in-time result.

To reproduce the advisory query from the checkout, use the locked environment and a private temp directory. Results may change as OSV updates its database.

```sh
advisories=$(mktemp -d)
python - <<'PY' > "$advisories/query.json"
import json
import tomllib
from pathlib import Path

packages = tomllib.loads(Path("uv.lock").read_text())["package"]
versions = [(item["name"], item["version"]) for item in packages if "registry" in item["source"]]
backend, = tomllib.loads(Path("pyproject.toml").read_text())["build-system"]["requires"]
versions.append(tuple(backend.split("==")))
print(json.dumps({"queries": [
    {"package": {"ecosystem": "PyPI", "name": name}, "version": version}
    for name, version in versions
]}))
PY
curl --noproxy '*' --fail --silent --show-error --max-time 35 \
  --json "@$advisories/query.json" https://api.osv.dev/v1/querybatch \
  --output "$advisories/results.json"
```

## Owner-authorized private setup and release gates

H5.3A verified authentication and transferred only `main` at `920b7e26912409738d77a92afa15857c25d37368` to the private development repository after confirming Actions were disabled. H5.3B verified private visibility, received the owner's confirmation of included allowances and enforced zero-overage limits, and enabled Actions with read-only workflow token permissions. GitHub rejected the dispatch before creating a run.

A push to the enabled repository triggers CI through the workflow's `push` event. Before any approved transfer, agree on a one-run procedure that accounts for that trigger. Verify current included standard Linux compute and shared artifact storage for one 25-minute job and one artifact retained for 14 days, and confirm the enforced block on paid overages. H5.4.3 completed the authorized single run and H5.5 verified all five files for the exact candidate. R-03 requires separate public release and public metadata disclosure authorization. [Verification record](#h543-hosted-validation-and-h55-acceptance) · [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Enforced budgets](https://docs.github.com/en/billing/how-tos/set-up-budgets)

## H5.4.1 release-tooling security remediation

The following historical December 3 assessment describes commit `1a162af`. The December 14 assessment supersedes its version floors and package candidates. [H5.4.1 checkpoint](#december-14-checkpoint-and-hosted-gate)

On 2026-12-03, H5.4 independently corroborated the successful private hosted run at `170b6a5cfa4aac7bf4f03fbf57308f4f91730748`. The retained five-file artifact measured 20,410 bytes with SHA-256 `6339c493b99cb3333120a2b30ea86526ec4ff7fa7962fa4c26c35f7857f1f8a4`. The review gave a conditional release pass and identified release-tooling and runtime security gaps. The hosted acceptance applies to that commit. The independent artifact, platform inventory and tracked benchmark captures are historical evidence.

### Tooling and advisory assessment

| Component | Observed versions, applicability and disposition |
| --- | --- |
| uv | GHSA-hq85-5cpj-mr62 affects versions below 0.13.4. The affected bundled CA was material to uv’s dependency downloads. Replaced 0.11.23 with 0.13.12. The macOS ARM64 official archive was downloaded using system HTTPS and matched the separately retrieved GitHub release-asset SHA-256 `d905e1a64548255c3ed1235fc933e5f7d0d5b7351d2b458c715d47577fe1412c` before extraction. The hosted Linux x64 archive uses SHA-256 `0bc2e0afabc7791518b20545e54bc5dec8c401b4063ce4b5060133a73210f8ee`. The image uses the pinned multi-platform uv index below. [Advisory](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62) · [Astral release](https://github.com/astral-sh/uv/releases/tag/0.13.12) |
| CPython and TLS | CPython 3.12.16 includes the CVE-2026-115557 fix and replaces hosted/local release Python 3.12.2 and image Python 3.12.12. Debian Bookworm `ca-certificates 20250419~deb12u2` includes DLA-4845-1. The installed Debian trust store and `certifi 2026.11.20` were checked directly for absence of `emSign ECC Root CA - G3`. Inherited system pip 25.0.1 in the Docker base carried vendored certifi 2024.08.30 with the affected root. The Docker build uninstalls that pip in an offline layer. Its files remain in the upstream layer and CPython’s dormant `ensurepip` wheel remains available. Supported install and validation use uv exclusively. [CPython release](https://www.python.org/downloads/release/python-31216/) · [Debian CA advisory](https://security-tracker.debian.org/tracker/DLA-4845-1) · [certifi advisory](https://github.com/advisories/GHSA-6q48-6c7w-9gw2) |
| Debian libraries | The ARM64 base contains glibc `2.36-9+deb12u14` and OpenSSL/libssl3 `3.0.22-1~deb12u2` with the reviewed CVE-2026-0861 and DLA-4859-1 fixes. The build upgrades just `zlib1g` to `1:1.2.13.dfsg-1+deb12u1` and `libzstd1` to `1.5.4+dfsg2-5+deb12u1` via signed Debian APT metadata. These libraries are present in the validation environment and used for compressed data by Python or system tooling. The reviewed packages address CVE-2026-27171, CVE-2026-85091 and CVE-2026-124851. The fixed harness consumes bounded synthetic fixture data and keeps isolation controls. [glibc tracker](https://security-tracker.debian.org/tracker/CVE-2026-0861) · [OpenSSL advisory](https://security-tracker.debian.org/tracker/DLA-4859-1) · [zlib advisory](https://security-tracker.debian.org/tracker/DLA-4951-1) · [zstd advisory](https://security-tracker.debian.org/tracker/DLA-4946-1) |
| Browser | Playwright 1.65.3 installs Chrome Headless Shell `159.0.8154.6`, revision `1255`, above the fix for CVE-2026-85046 present in Chromium 151.0.7922.34. The locked Linux driver retains `chrome-headless-shell-linux64/chrome-headless-shell`. The hosted smoke check retains the root-owned exact executable, scoped AppArmor profile, non-root Chromium, disabled-sandbox flag rejection and renderer seccomp verification. Actual Ubuntu AppArmor behavior is pending. [Playwright release](https://github.com/microsoft/playwright-python/releases/tag/v1.65.3) · [Chromium advisory](https://chromereleases.googleblog.com/2026/09/stable-channel-update-for-desktop_01882797386.html) |
| Node.js | Local system Node 24.14.1 runs only `node --check` on the tracked dashboard script. The prior hosted job reported 22.23.5, which includes the November security fixes. The Playwright driver used locally reported Node 26.14.0, above the 26.13.1 security release. The reviewed network-facing HTTP/TLS, permission and VM paths are outside the syntax-only command. The next run records the actual hosted version. [Node security release](https://nodejs.org/en/blog/vulnerability/november-2026-security-releases/) |
| Ollama | The installed local 0.34.2 precedes the CVE-2026-103663 fix in 0.35.0. The advisory affects the model pull API. Use a maintained runtime at least 0.35.0 with the pinned cached Qwen3 digest, loopback and cloud disabled. Fresh inference is deferred pending separate approval for the runtime upgrade. H4.1 independently verified genuine local inference and validation on both fixtures with the original environment. [CERT Polska advisory](https://cert.pl/en/posts/2026/10/CVE-2026-103663/) · [Ollama releases](https://github.com/ollama/ollama/releases) |
| setuptools | The 42-version PyPI query, including the separate backend, returned three IDs for setuptools 80.9.0, representing the two previously reviewed advisories. Supported locked editable installs and the Linux image dev sync use neither affected distribution path. Preserve the owner-approved pin and the exclusions for macOS sdist creation and legacy Windows wheel installation. [Advisory applicability](#dependency-advisory-review) |

The lock revision changed from 3 to 5 when uv resolved the updated Playwright package. Full lock comparison showed Playwright `1.62.0 → 1.65.3` with new source and wheel hashes and removal of its unneeded transitive `pyee 13.0.1`. All unrelated parsed package records matched. The fresh local setup resolved 42 records and installed 41 distributions, including SchemaShield editable. [Clean checkout setup](../../README.md#setup) · [Browser commands](../../README.md#reproduce-the-browser-tests)

### Trusted image and bundle records

The base references are OCI index digests. Both replacement indexes contain ARM64 and AMD64 manifests. The `bundle_sha256` implementation iterates sorted registered paths and feeds each UTF-8 path, a NUL separator and the SHA-256 of its exact bytes into a combined SHA-256. `Dockerfile.validation`, `pyproject.toml` and `uv.lock` participate in the hash. The original provider fixtures and harness are preserved. The holdout build applies the same inputs to the existing registered holdout workspace.

| Reference | Previous | H5.4.1 |
| --- | --- | --- |
| Python slim Bookworm index | `3.12.12@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c` | `3.12.16@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` |
| uv OCI index | `0.11.23@sha256:d0a0a753ab981624b49c97abc98821c1c09f4ca69d1ef5cee69c501be3d88479` | `0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb` |
| Primary bundle | `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` | `99dcce5852b6193071c41c06ef3237ec064fe84cdc965d39d101b37817afa12d` |
| Holdout bundle | `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e` | `81a8b5fcc6c75935517957052446da3583305fb6239a985af6eb5db3ab426e68` |
| Primary Linux ARM64 image | `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` | `sha256:7c4a94cacb04df7a3b2ea59666dfccbeb7782c01e2ff708e0fb7ca0fa7d44078` |
| Holdout Linux ARM64 image | `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07` | `sha256:690655ba095edb5d2f8bc253f4c2e4e7c22ab3dd25e274bc3db96efc0c9ad1ba` |

Both final ARM64 images report identical inventories of 105 Debian binary packages from 73 source packages and 38 Python distributions in `/opt/validation`. They use CPython 3.12.16, uv 0.13.12, OpenSSL 3.0.22 and SQLite 3.40.1 (`libsqlite3-0 3.40.1-2+deb12u2`). The local machine uses Docker Desktop 4.101.0 with Engine 29.10.1, containerd 2.4.2, runc 1.5.3, docker-init 0.19.0, Go 1.27.4 and BuildKit 0.35.1. The inventory came from read-only, network-isolated `dpkg-query` and Python distribution metadata in both images. The 2026-12-03 OSV Debian query returned 162 raw records after the final patch, including overlaps and source-level findings. For example, the remaining zlib-family CVE-2023-45853 concerns MiniZip, which is absent from both image inventories. The workflow’s fixed harness uses trusted fixture inputs and never accepts arbitrary databases or archives. Metadata matching has incomplete coverage of bundled binaries, GitHub action internals and downstream backports. Package matches still need path and distribution review. The local inventories and advisory results are retained with the private verification records. [Debian MiniZip assessment](https://security-tracker.debian.org/tracker/CVE-2023-45853) · [OSV](https://osv.dev/)

### Hosted runtime gate

The previous successful job and GitHub’s published Ubuntu 24.04 tool inventory report Engine 28.0.4. That job did not record containerd, runc or the effective BuildKit version. Engine 28.5.2 shipped fixes for the reviewed runc advisories, including GHSA-9493-h29p-rfm2. Newer runc 1.5.3 includes the checkpoint/restore fix CVE-2026-119101. SchemaShield does not checkpoint or restore containers. Engine 29.10.1 includes the reviewed recent Engine and BuildKit fixes, and its supported package set provides the reviewed platform runtime. The gate intentionally rejects unknown versions and older stacks, including any Ubuntu-packaged backports that have not been separately verified. [GitHub runner inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md) · [Docker Engine 28](https://docs.docker.com/engine/release-notes/28/#2852) · [Docker Engine 29](https://docs.docker.com/engine/release-notes/29/#29101) · [runc advisory](https://github.com/opencontainers/runc/security/advisories/GHSA-9493-h29p-rfm2) · [runc 1.5.3](https://github.com/opencontainers/runc/releases/tag/v1.5.3)

Before any build, the workflow queries the same Unix socket as validation. It checks the default Docker context, Linux AMD64 daemon, default `runc` runtime and default Docker-driver builder. It requires Engine 29.10.1, containerd 2.4.2, runc 1.5.3 and BuildKit 0.35.1 or later stable versions. `environment.json` records daemon components, Go, kernel, Buildx and effective BuildKit plus the observed Chromium version and sandbox result. `validation-images.json` records the actual package inventories from both AMD64 images run by ID. The five-file allowlist and fourteen-day retention are preserved.

The bounded fallback is a runner-only upgrade through the existing official Docker APT repository and its scoped key, followed by service restart and a repeat of the same runtime gate on the original socket. The locally verified Docker-signed Noble AMD64 index contains `docker-ce` and `docker-ce-cli` at `5:29.10.1-1~ubuntu.24.04~noble`, `containerd.io` at `2.4.2-4~ubuntu.24.04~noble` and `docker-buildx-plugin` at `0.39.1-1~ubuntu.24.04~noble`. The package index matched its signed SHA-256. Downloaded `docker-ce` and `containerd.io` packages matched the signed index. The extracted `runc` binary identified build `v1.5.3-0-g46365c62`. A managed runner should first simulate the transaction and reject unrelated removals or repository changes. Applying the candidate transaction, service restart, actual component versions on that runner, and total runtime within 25 minutes remain unverified. Hosted readiness is blocked until the standard runner already meets the gate or the scoped provisioning path has been validated and separately authorized. [Docker installation](https://docs.docker.com/engine/install/ubuntu/) · [Docker signed package index](https://download.docker.com/linux/ubuntu/dists/noble/InRelease) · [GitHub runner provisioning](https://github.com/actions/runner-images/blob/main/images/ubuntu/scripts/build/install-docker.sh)

Both local schema-3 benchmark modes passed all 28 scenarios. Classification and change context matched 24/24, observed localization and linkage 13/13, and expected-empty localization 11/11. All six selected unsafe probes were rejected and all 28 fixture snapshots were byte-identical before and after. Docker confirmed 2/2 independent baselines, 0/2 canonical v2 results for the original adapter and 2/2 deterministic repairs. The final Docker receipts bound the candidate, image ID, bundle SHA and isolation results for both fixtures. [Local verification record](../../PROGRESS.md#2026-12-03--h541-release-tooling-security-remediation)

## December 14 checkpoint and hosted gate

This section records the historical H5.4.1 checkpoint. H5.4.2 implemented the provisioning path and H5.4.3 exercised it. [Hosted verification](#h543-hosted-validation-and-h55-acceptance)

The recovered checkout was clean at `1a162af21365127d8c11f1f6bc7677b74044629f`. That local commit had already completed the December 3 remediation and ARM64 verification. Authenticated read-only GitHub queries confirmed private visibility, default branch `main` at `170b6a5cfa4aac7bf4f03fbf57308f4f91730748`, and a successful private run at that same SHA. The host's default uv 0.11.23 and checkout's Python 3.12.2 environment were older than the verified toolchain. The rerun used project-private tools and a separate environment. Raw inventories, scan responses, build logs, JUnit and both benchmark reports are retained with the private verification records.

| Component | December 14 disposition |
| --- | --- |
| uv and Python | Both 0.13.12 and 0.13.15 satisfy Astral’s 0.13.4 fix for the compromised emSign root. Selected current 0.13.15 for the refreshed build. Verified the ARM64 archive against official release metadata, pinned the Linux x64 checksum in CI and the multi-architecture index in the Dockerfile. CPython 3.12.16 is still the latest 3.12 source release. The official slim Bookworm index still resolves to the December 3 digest. [Astral advisory](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62) · [Release assets](https://github.com/astral-sh/uv/releases/tag/0.13.15) · [Python releases](https://www.python.org/downloads/source/) |
| Image packages | Applied the signed Bookworm updates for installed glibc binaries at `2.36-9+deb12u15` and util-linux binaries at source version `2.38.1-5+deb12u4`. Both ARM64 inventories match across 105 binary packages from 73 sources and 38 Python distributions. The December 3 zlib, zstd, OpenSSL, CA and offline pip dispositions still apply. [DLA-4975-1](https://security-tracker.debian.org/tracker/DLA-4975-1) · [DLA-4976-1](https://security-tracker.debian.org/tracker/DLA-4976-1) |
| Browser and Node | The December 8 Chrome security release postdates the old 159.0.8154.6 shell. Playwright 1.66.0 specifies Chromium 160.0.8195.19, revision 1259. Its driver reports Node 26.15.0. The existing revision 1234 cache was preserved. The new shell ran with the existing sandbox flag on macOS. Linux AppArmor attachment and renderer seccomp were later verified in H5.4.3. System Node 24.14.1 only parsed the tracked dashboard script. The syntax command has no server, TLS session, permission-model inputs or third-party script execution. [Chrome fixes](https://chromereleases.googleblog.com/2026/12/stable-channel-update-for-desktop_01009249016.html) · [Playwright browser manifest](https://github.com/microsoft/playwright/blob/v1.66.0/packages/playwright-core/browsers.json) · [Node security release](https://nodejs.org/en/blog/vulnerability/december-2026-security-releases) |
| Ollama | Installed 0.34.2 predates the model-pull API fix in 0.35.0. The cached Qwen3 8B manifest SHA-256 matched the accepted pin and all referenced blob paths existed. Inference was deferred. The model evidence remains the independent H4.1 run. [CERT Polska](https://cert.pl/en/posts/2026/10/CVE-2026-103663/) |
| setuptools | The final OSV queries covered the 41 third-party lock records plus the pinned backend. Only setuptools 80.9.0 matched, with the same three IDs covering two advisory families. Its approved editable-install scope still excludes macOS source distribution creation and legacy Windows wheel installation. [Backend review](#dependency-advisory-review) |

The December 14 OSV Debian queries returned 170 raw source-package matches against the recovered images and 160 against the refreshed inventories. Both new DLA records and their eight constituent CVE matches cleared. Several other matches still apply at the package level. The fixed harness accepts no external SQL, SQLite ZIP tables, Perl metadata, RPC peers, POSIX regex patterns, message catalogs or user-selected locales. The validator has no external DNS route. These restrictions bound exposure to the newly reported SQLite, Perl, libtirpc and glibc findings. Build-time dependency retrieval uses the network. Package matching and the bounded test run do not establish universal reachability or clear these packages for redistribution. [SQLite authorizer](https://security-tracker.debian.org/tracker/CVE-2026-145577) · [SQLite ZIP](https://security-tracker.debian.org/tracker/CVE-2026-145576) · [Perl](https://security-tracker.debian.org/tracker/CVE-2026-148636) · [RPC](https://security-tracker.debian.org/tracker/CVE-2026-141999) · [glibc regex](https://security-tracker.debian.org/tracker/CVE-2026-145112) · [catalogs](https://security-tracker.debian.org/tracker/CVE-2026-146837) · [locales](https://security-tracker.debian.org/tracker/CVE-2026-146838) · [DNS](https://security-tracker.debian.org/tracker/CVE-2026-148716)

| Trusted fixture | Bundle SHA-256 | Local Linux ARM64 image ID |
| --- | --- | --- |
| Primary | `bb9f143315ed470ee7529150dcffac2f60d07aa1157973aa98d4b0ccb99290ca` | `sha256:3cda3243be62a72cbb7cd72596505b472eb8e18597a93199320bcf60e6a2c22b` |
| Holdout | `53e43ee661ca0cafff4ed4f8c4de23d902e985d3a9df80d674753cb94665dc7f` | `sha256:ba84382e889a3a2d4181440925bb52af66797ffce76f0fd4cbdf4da8234bb0f1` |

Local execution reused Desktop 4.101.0, Engine 29.10.1, containerd 2.4.2 and runc 1.5.3. Both builds used a temporary, digest-pinned BuildKit 0.35.2 builder (`moby/buildkit@sha256:806a47f64ca083ba5729962932a9a5221cce2caf09948e20e671161835091f0c`). The older embedded builder was 0.35.1. Local validation used the fixed trusted images over the local socket, with the existing constrained container settings. Both candidate receipts matched the corresponding image ID and recomputed bundle, passed five checks and confirmed cleanup. Stale-bundle execution returned code 21 before adapter checks. [Docker Engine fixes](https://docs.docker.com/engine/release-notes/29/#29102) · [BuildKit release](https://github.com/moby/buildkit/releases/tag/v0.35.2)

**Historical H5.4.1 blocker.** The effective default Linux AMD64 daemon must report Engine ≥29.10.2, containerd ≥2.4.3, runc ≥1.5.3 and its Docker-driver builder BuildKit ≥0.35.2 before building either image. The published Ubuntu 24.04 inventory `20261129.29.1` reports Engine 28.0.4. Docker’s signed Noble index provides CE/CLI `5:29.10.2-1~ubuntu.24.04~noble`, containerd.io `2.4.3-1~ubuntu.24.04~noble` and Buildx `0.39.1-1~ubuntu.24.04~noble`. The InRelease signature, package index size and SHA-256, and all four package archives were verified. The extracted AMD64 dockerd lists BuildKit v0.35.2 in its Go dependency metadata. The packaged runc contains build identifier `v1.5.3-0-g46365c62`. At this checkpoint the runner provisioning, effective runtime, AMD64 inventories, AppArmor, timing and artifact checks were still open. H5.4.3 subsequently completed them. [Hosted verification](#h543-hosted-validation-and-h55-acceptance) · [Runner inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md) · [Signed Noble index](https://download.docker.com/linux/ubuntu/dists/noble/InRelease) · [containerd release](https://github.com/containerd/containerd/releases/tag/v2.4.3)

## H5.4.2 runner-only Docker provisioning

The standard Ubuntu 24.04 AMD64 runner image `20261129.29.1` publishes Docker Engine 28.0.4. Its build script removes the Docker APT source and key after image preparation. H5.4.2 reuses a qualifying active runtime and otherwise provisions from four official Noble AMD64 archives. CI checks each archive's SHA-256, size, package name, version and architecture before APT can read it. The checked-in archive manifest is derived from the retained December 14 `InRelease` and `Packages.gz`. An isolated verification repeated the signature check against Docker's primary key fingerprint `9DC858229FC7DD38854AE2D88D81803C0EBFCD88`, checked the index hash and size against the signed release, then matched each manifest entry and retained archive against the signed index. No APT source, signing key or convenience installer is added to the runner. [Runner inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md) · [Runner image provisioning](https://github.com/actions/runner-images/blob/main/images/ubuntu/scripts/build/install-docker.sh) · [Docker package guidance](https://docs.docker.com/engine/install/ubuntu/) · [Pinned archives](../../.github/scripts/docker-noble-amd64.json)

| Package or component | Reviewed version and basis |
| --- | --- |
| Docker CE and CLI | `5:29.10.2-1~ubuntu.24.04~noble`. Engine 29.10.2 ships BuildKit 0.35.2, including December fixes for local source handling and stability, and updated Go dependencies. BuildKit 0.35.2 is verified in the AMD64 daemon's Go dependency metadata. [Engine 29.10.2 release notes](https://docs.docker.com/engine/release-notes/29/#29102) |
| containerd.io | `2.4.3-1~ubuntu.24.04~noble`. The effective containerd 2.4.3 release includes registry pull fixes, AppArmor socket hardening and a security update to the bundled go-jose dependency. The standalone service version is checked independently of dockerd's compiled client libraries. [containerd 2.4.3](https://github.com/containerd/containerd/releases/tag/v2.4.3) |
| runc | The `containerd.io` archive carries runc `1.5.3`, build `v1.5.3-0-g46365c62`. This release fixes CVE-2026-119101 in checkpoint/restore and contains mount-hardening fixes. The hosted workflow uses ordinary container execution. [runc 1.5.3](https://github.com/opencontainers/runc/releases/tag/v1.5.3) |
| Buildx | `0.39.1-1~ubuntu.24.04~noble` supplies the CLI plugin. The BuildKit version comes from inspecting the daemon's active builder. [Buildx 0.39.1](https://github.com/docker/buildx/releases/tag/v0.39.1) |

The H5.4.1 test daemon on macOS reports Engine 29.10.1 and containerd 2.4.2, both below the hosted floor. Its Desktop-embedded BuildKit 0.35.1 also falls below the floor. The temporary patched BuildKit 0.35.2 used for H5.4.1 covered the local build step only. Those tests are evidence for the trusted fixture workflow and ARM64 images. The workstation runtime would fail the hosted gate.

### Provisioning and runtime attestation

1. The workflow invokes `.venv/bin/python .github/scripts/hosted_docker.py` in a seven-minute step on the existing standard Ubuntu job. The script confirms the runner environment, local default context, CLI and Buildx plugin paths, and the daemon listening on the validator's `/var/run/docker.sock`. It records current versions, service process identities, and storage details in `environment.json`.
2. Reuse a conforming stack. For a stack below the floor, retrieve the four manifest archives from the official HTTPS origin into runner temp. The dependency solver sees the four local files and the runner's installed packages. Both the simulation and installation disable configured APT sources for that invocation. The simulation requires exactly the four reviewed archive versions and rejects additional packages, configurations and removals. Docker CE requires containerd.io ≥2.1.5, an appropriate CLI, libc6 ≥2.34, and the listed system packages. containerd.io requires libc6 ≥2.38 and libseccomp2 ≥2.5.0. The local solver used real archive control metadata and a synthetic Noble installed-package status. The real runner repeats that check before stopping either service.
3. Refuse active Docker containers or containerd shims. Stop Docker socket activation and Docker together, then stop containerd. Refuse leftover daemons or shims. Install the four archives without removals or recommended packages and retain existing conffiles. After package scripts, reload systemd, repeat the stop check, then start containerd and Docker in order. Use finite systemctl deadlines and poll the same Unix socket for up to 30 seconds for Docker API readiness. Package installation and service changes occur once in that disposable job.
4. Verify systemd's main PIDs against the running process table and `/proc` executable and argv. Reject deleted binaries, competing processes and alternate runc or shim paths. Compare Docker API versions with the active containerd server queried via `ctr` on the packaged service socket and with the resolved runc binary. Require the default runc and local Docker-driver builder, with Engine and CLI ≥29.10.2, containerd ≥2.4.3, runc ≥1.5.3 and BuildKit ≥0.35.2. Record the effective versions and any bounded failure in the existing environment evidence. A connectivity, topology or version failure stops the job before trusted builds.

### Builds, Chromium and release evidence

The signed Engine package supplies the reviewed BuildKit version directly. H5.4.2 uses the embedded `default` builder and checks its reported version, endpoint and driver. The earlier digest-pinned external builder was needed because the local Desktop builder was older. On the hosted runner the signed daemon archive pins the embedded build implementation and avoids creating a privileged helper container. Explicit `--platform linux/amd64 --load --provenance=false` requests single-platform images in the same daemon for the primary and holdout. Docker 29 normally retains the legacy store on an upgrade from 28 and defaults to the containerd store on a fresh install. The job records the actual storage driver and leaves the storage configuration in place. It inspects both loaded images by tag, verifies Linux AMD64, recomputes their embedded bundle hashes in isolated containers by ID, and compares each with its corresponding workspace bundle. Package and Python inventories come from those same isolated images. Cleanup checks cover validators, inventory containers, builder containers and builder volumes. [Docker image stores](https://docs.docker.com/engine/storage/containerd/) · [Docker builder driver](https://docs.docker.com/build/builders/drivers/docker/)

The root-owned Chromium executable, exact AppArmor attachment, non-root launch, sandbox flag checks, and renderer seccomp checks are preserved. Playwright 1.66.0 maps Linux AMD64 to `chrome-headless-shell-linux64/chrome-headless-shell`, as expected by the workflow. All four browser tests and the startup smoke check remain in the job. H5.4.3 subsequently verified the actual Linux executable, AppArmor profile attachment and renderer seccomp. [Playwright browser manifest](https://github.com/microsoft/playwright/blob/v1.66.0/packages/playwright-core/browsers.json)

H5.4.2 ended with a locally prepared workflow. H5.4.3 exercised the package resolver, service restart, AMD64 builds, Chromium sandbox and artifact upload in the separately authorized standard Ubuntu 24.04 AMD64 job. The job retained its 25-minute timeout, read-only token permissions and fourteen-day artifact retention. [Hosted verification](#h543-hosted-validation-and-h55-acceptance)

## H5.4.3 hosted validation and H5.5 acceptance

The private repository ran H5.4.3 at `5fef79afaea9f894b94bf64f9e2c8a48af6630ea`. The push triggered one private hosted run, attempt 1. It succeeded in 3m 04s overall, with a 3m 01s job. H5.5 independently accepted this exact technical candidate. H5.6 records that acceptance in a documentation-only descendant. The hosted run belongs to the technical candidate.

The runner provisioned Docker Engine and CLI 29.10.2, containerd 2.4.3, runc 1.5.3, BuildKit 0.35.2 and Buildx 0.39.1. The evidence records the restarted daemon PIDs, executable and shim paths, effective versions, and `overlay2` image store. The provisioning manifest matched the four official Noble archives verified against Docker's signed package index. The successful job attests that the archive and exact-package-plan checks passed. The raw successful APT transcript was not retained.

Both trusted Linux AMD64 images were rebuilt from the pinned bases. Each inventory contained 105 Debian binary packages and 38 Python distributions. H5.5 inspected the inventories and recomputed both bundle hashes from the candidate, then matched them to the embedded hashes and the four baseline and candidate receipts. The older ARM64 image IDs remain historical evidence. The hosted environment used CPython 3.12.16, uv 0.13.15, Playwright 1.66.0 and Node.js 22.23.5. Chromium 160.0.8195.19 passed the non-root smoke check with the scoped AppArmor profile, renderer seccomp and the global user namespace restriction enabled.

The default suite passed 480 tests with ten expected opt-in skips. All ten separately executed opt-ins passed, including six real Docker cases, three real interruption recovery cases within those six, and four Chromium cases. The M2 byte comparison and Docker and builder cleanup passed. Both schema-3 benchmarks matched all 28 expected outcomes. Classification and scoped change context were each 24/24, observed localization and linkage each 13/13, and expected-empty localization 11/11. Docker recorded 2/2 independent baselines, 0/2 canonical v2 outputs from the original adapter and 2/2 validated deterministic repairs. All six selected unsafe proposals were rejected and fixture snapshots changed in 0/28 cases.

H5.5 independently verified the exact five retained files in the private artifact (`environment.json`, `validation-images.json`, `tests.json`, `diagnostics.json`, and `deterministic.json`). The archive was 23,819 bytes. Its independently computed SHA-256 matched GitHub's digest `e419493bb8d8551b243e3e50d463f9a8ae55cecd142ae5ea10188b2c83d6130c`. The archive and bounded logs are retained locally outside the tracked tree.

The advisory disposition remains scoped to the evaluated workflow and execution paths. The [H5.4.1 review](#december-14-checkpoint-and-hosted-gate) records residual Debian matches and the setuptools distribution exclusions. The observed workstation Engine 29.10.1, containerd 2.4.2 and embedded BuildKit 0.35.1 remain below the hosted floors. Ollama 0.34.2 predates the reviewed model-pull fix. The genuine local Ollama results remain historical H4.1 evidence.

The owner selected a sanitized source snapshot. The development history remains private. Public release still requires separate owner authorization. [Snapshot provenance](../../RELEASE_PROVENANCE.md)
