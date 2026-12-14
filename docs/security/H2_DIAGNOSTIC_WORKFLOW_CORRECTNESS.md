# H2 diagnostic and workflow correctness

Historical review commands that reference earlier Git commits require the private development history. Use the [current setup](../../README.md#setup) for the source snapshot.

H2 addresses five release-blocking findings from the audit of `71b5e16154459d5ad4813b05c5946c1d02b29e73`. Work started from the independently accepted H1 and H1.1 commit `a7cd50882a23ed54e9830032d584a08d425f683a` on a clean `main`. The independent review of `6167a3087460d35cdddfe379aa2d23270583108d` gave a conditional pass. A-02, A-04, and A-05 were resolved. A-01 and A-03 were partially resolved and required the [H2.1 corrections](#h21-remediation). Independent H2 acceptance belongs to the reviewer and owner.

| Finding | Disposition | Before | After |
| --- | --- | --- | --- |
| A-01 | Conditional review required H2.1 for metadata validation | Example strings named `$ref` were traversed as references. Invalid operation deprecation types were accepted. | Example data loads. Real reference positions use typed local pointers. Non-boolean deprecation is rejected. |
| A-02 | Implemented and verified | Both numeric directions were breaking. | Unconstrained integer-to-number is compatible for requests. Number-to-integer is compatible for responses. |
| A-03 | Conditional review required H2.1 for non-executing expressions | A read after a local overwrite was observed. A JSON call alone could localize the read to multiple response representations. | Possible mutation and ambiguous representation yield unknown evidence. The original adapter still localizes to line 18. |
| A-04 | Implemented and verified | A comment insertion left the analysis at line 18 while the accepted proposal targeted line 19. An altered output key and a reformatted hint also allowed proposal. | All three drift probes return a conflict before a proposal is stored. Explicit analysis in a new incident locates the commented adapter at line 19. |
| A-05 | Implemented and verified | Baseline invoked the proposal provider, and restored verification invoked candidate execution. | Four mode-specific checks run baseline and restored behavior independently. Applied verification runs the journaled live source against v2. Candidate receipts still require all five checks. |

## A-01 · OpenAPI reference positions

The old graph preflight followed any string-valued `$ref` member before normalization. With the new regressions first applied, the loader rejected a valid external-looking example string as an external reference. A nested example string was treated as a missing pointer. The original loader accepted string, number, and object values for operation deprecation. It also accepted a non-string reference in an unused Example Object, reference siblings with an unknown finding, and an example's schema-shaped value as a schema target. Together the initial loader run reported 8 failed and 37 passed.

The graph preflight indexes slots in OpenAPI 3.0 paths, operations, component maps, schema and content structures, and recognized nested reference-bearing positions. It resolves a local pointer only when its target is an indexed slot of the same kind. Expansion checks run before normalization. The byte limit is 1 MiB, reference hops are capped at 16, traversal depth at 64, and graph visit count at 100,000 per pass. The Operation Object checks that a supplied `deprecated` is boolean. The existing `openapi-spec-validator` 0.9.0 corroborated both example fixtures and all five deprecation fixtures, without following external example data. All planned validator checks ran. [OpenAPI 3.0.3 Reference Object](https://spec.openapis.org/oas/v3.0.3.html#reference-object)

External and wrong-kind references, siblings, malformed pointers, cycles and over-limit input fail closed. Reference Objects with siblings and Path Item references with siblings are outside SchemaShield's subset. Preflighting local references in unsupported structures does not add comparison support for parameters, headers, links, callbacks, security, composition, or arrays. Link `operationRef`, discriminator mappings, example `externalValue`, and arbitrary data URLs are never dereferenced. OpenAPI 3.1 and YAML are outside the loader's scope.

Implementation and regressions. [Structural preflight](../../src/schemashield/contracts.py#L178) · [Operation normalization](../../src/schemashield/contracts.py#L444) · [Example and deprecation tests](../../tests/unit/test_contracts.py#L240)

```sh
.venv/bin/python -m pytest -q tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/integration/test_m2_diagnostics.py \
  tests/integration/test_provider_contracts.py tests/unit/test_m6_benchmark.py
```

## A-02 · Primitive value sets

The comparator previously marked any primitive type change as breaking. The new four-direction checks reproduced two failures and 20 passes before the fix. Client inputs flow to the new request schema, and new response values flow to the existing client. The comparator checks containment in those directions. It retains the original change kind, ID inputs, ordering, and pointers. Equal primitive types produce no type change. Disjoint supported primitive changes remain breaking.

Required object fields and boolean `additionalProperties` retain their separate comparisons. Cases with `enum`, `multipleOf`, `format`, `nullable` and other unsupported value constraints still produce unknown findings. H2 leaves the existing scope for arrays, composition, and numeric bounds intact.

Implementation and regressions. [Primitive comparison](../../src/schemashield/comparison.py#L202) · [Directions and constraints](../../tests/unit/test_comparison.py#L153)

```sh
.venv/bin/python -m pytest -q tests/unit/test_comparison.py \
  tests/integration/test_m2_diagnostics.py tests/unit/test_m6_benchmark.py
```

## A-03 · Response provenance

The old scanner retained its `payload` name binding after a write through a subscript. It also retained provenance after alias assignments, dictionary mutation methods, and unknown straight-line calls. The old filter associated a matching AST read with a compared 2xx JSON response even when the contract declared a second status or media type. The pre-fix AST and repair run had 9 failures and 62 passes. Existing ambiguous branches already downgraded provenance.

The scanner keeps a binding only through a narrow set of assignments and inert expressions on the registered client-to-JSON chain. A subscript write, alias escape, mutation method, uncertain call or unsupported statement discards the chain. A change can retain syntactic evidence even after the binding becomes unknown. Exact representation requires a single declared concrete status and media type in the old operation. Proposed repairs require that same singleton representation in the target as well. The classifier assumes the registered client's method and JSON behavior, and a contract-conforming response. It cannot prove execution, branch reachability, runtime status or header values, or arbitrary Python side effects. The simple `raise_for_status()` shape is understood as part of the chain. Status guards, header checks, data aliases, and general control-flow analysis are outside this subset.

| Status | Reason | Meaning |
| --- | --- | --- |
| `observed` | `literal_dictionary_subscript`, `literal_dictionary_get` | A potentially evaluated literal field read follows the supported source binding and the operation has a unique declared response representation. Its execution can depend on the runtime path. The getter is diagnostic only. Repair also requires one unambiguous subscript and the trusted migration hint. |
| `unknown` | `unverified_response_origin` | A literal expression has the field's spelling, and the scanner cannot establish its response origin. |
| `unknown` | `ambiguous_response_representation` | The operation-to-JSON chain exists, and declared status/media selection is ambiguous. |
| `unknown` | `dynamic_dictionary_key` | A computed key obstructs a static field match. The evidence says whether the origin also remains ambiguous. |
| `unknown` | `no_literal_match` | No matching literal read was established. |
| `unknown` | `unsupported_impact_kind` | The change is outside the localizable response change kinds, fields, status classes or media types. |
| `unknown` | `unregistered_operation` | The operation has no registered adapter. |
| `unknown` | `adapter_unavailable` | The registered path failed safe reading or Python parsing. |

Compatible changes emit no impact row. Regression coverage includes the original literal-key read, overwritten payload, alias mutation, dictionary `update` and `pop`, unknown calls with and without the payload, ambiguous branches, multiple statuses and media types, computed keys, unsafe paths, and planner abstention.

The only intentional M2 snapshot change is the observed line 18 evidence. It now reads `Literal key read from GET /payments/demo-001 JSON with one declared response representation (200 application/json)`. The location, expression, classifications, IDs, contract hashes, and ordering stayed the same. Historical M3 and M4 captures retain their recorded messages and receipts. The independent benchmark labels are unchanged.

Implementation and regressions. [AST binding and eligibility](../../src/schemashield/impact.py#L194) · [Overwrite and other side effects](../../tests/unit/test_impact.py#L241) · [Planner abstention](../../tests/unit/test_m3_repair.py#L338)

```sh
.venv/bin/python -m pytest -q tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/integration/test_m2_diagnostics.py tests/unit/test_m6_benchmark.py
set -o pipefail
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
```

## A-04 · Analysis and candidate binding

The incident service persisted one diagnostic and separately computed a new diagnostic during proposal. A local before-fix probe inserted a comment before the return statement. The result was `PROPOSED` with observed line 18 and candidate line 19. A change to the canonical output key produced `PROPOSED` at line 18, as did adding whitespace to the trusted hint. The old implementation already refused drift in either incident contract hash.

Diagnostics now hash the exact bytes analyzed by the AST scanner. The existing `ANALYZED` event records adapter SHA-256, both contract SHA-256 values, the raw migration hint SHA-256 when readable, and a digest of ordered change and impact evidence. The live snapshot and persisted rows must match that binding before proposal or retry, validation, approval, and apply. Candidate verification independently checks the input hashes again. The service holds the same workspace lock and honors the expected incident version. The SQLite schema remains version 1.

Create a new incident and call `/analyze` with its current version to reanalyze after drift. The original incident and events remain available. Existing historical rows without the event binding are readable and cannot proceed through proposal, validation, approval, or apply. A historical applied incident retains its byte-matched journal rollback. Reanalysis can produce a fresh proposal after a line shift. The validation image must still agree with the trusted fixture and its contents. The workspace lock coordinates SchemaShield writers. External filesystem writers remain outside that lock.

Implementation and regressions. [Snapshot collection](../../src/schemashield/diagnostics.py#L43) · [Binding and persisted evidence](../../src/schemashield/incident_evidence.py#L18) · [Incident checks](../../src/schemashield/incidents.py#L259) · [Drift, restart, concurrency and historical evidence](../../tests/unit/test_m4_incidents.py#L510)

```sh
.venv/bin/python -m pytest -q tests/unit/test_m4_incidents.py \
  tests/integration/test_m4_api.py tests/integration/test_operator_authorization.py \
  tests/unit/test_m3_repair.py
```

## A-05 · Independent Docker verification

The old baseline passed through `run_repair`, which called the configured provider. Both the Ollama and failing-provider probes observed one call before the baseline could finish. The old restored endpoint invoked the five-check candidate run. A restored-verification test made the candidate path unavailable and reproduced the resulting failure. The corrected source verification paths have their own mode, result type, and adapter SHA-256. The live adapter is re-read after the isolated check, and apply and restore evidence is tied to the versioned mutation journal.

Applied verification rechecks the candidate receipt, approval audit and policy against a private original reference, then stages the live applied bytes. Restored verification uses the journaled original hash, rollback snapshot, and recorded contract identities. It stages the live restored bytes and can run with an unavailable candidate runner and a missing migration hint. Baseline hashes the original live source against the trusted image. It requires a disposable workspace whose live source matches that image's original fixture.

Implementation and regressions. [Dashboard baseline and integration](../../src/schemashield/dashboard_verification.py#L46) · [Trusted harness dispatch](../../validation/harness.py#L169) · [Result and receipt checking](../../src/schemashield/validation.py#L342) · [Receipt substitution regression](../../tests/unit/test_m4_incidents.py#L647) · [Provider independence and unavailable candidate execution](../../tests/integration/test_m5_dashboard.py#L63) · [Real Docker lifecycle](../../tests/e2e/test_m4_docker.py#L236) · [Chromium lifecycle](../../tests/e2e/test_m5_browser.py#L92)

```sh
.venv/bin/python -m pytest -q tests/integration/test_m5_dashboard.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers" \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e
```

### Verification modes and receipts

| Mode | Isolated checks | Bound source |
| --- | --- | --- |
| `baseline` | Both provider contracts, canonical original v1 output, expected original v2 missing field | Original live adapter and trusted image |
| `candidate` | All four original checks and canonical candidate v2 output | Policy-verified proposed bytes, original image source, and both contract hashes |
| `applied` | Provider v2 contract and canonical v2 output | Actual applied bytes matching the approved candidate and journal |
| `restored` | Both provider contracts, canonical restored v1 output, expected restored v2 missing field | Actual restored bytes matching the journaled original and the trusted image |

The same runner inspects container restrictions before start. The harness verifies the runtime boundary, image-file hashes, and mounted adapter bytes before executing a mode's fixed worker set under the shared deadlines. Checks run without container networking, with UID/GID 65532, dropped capabilities, no new privileges, read-only root and file mount, a restricted 16 MiB scratch tmpfs, one CPU, 256 MiB and 64 processes. Output and cleanup remain bounded. Original-source modes also compare the mounted bytes to the baked original.

The candidate receipt requires candidate mode in its structured log, a candidate hash, the current test bundle, five named checks, the expected exit code and verified cleanup. Only candidate mode can produce the candidate-regression exit that permits a retry. Source evidence uses `adapter_sha256` and mode-specific test names. Substituting baseline or restored evidence into a candidate receipt failed approval even after recomputing and updating the receipt checksum and audit value. Earlier candidate records keep their original receipt bytes and are historical evidence. Old logs lack the H2 mode field and old bundles have a different digest. Fresh approval or apply requires a new analysis and validation in an H2 workspace.

### Trusted image builds

The trusted input changes are [the protocol and bundle module](../../src/schemashield/_validation_bundle.py) and [the harness](../../validation/harness.py). The Dockerfile, lockfile, original adapter, provider snapshots, and hint stayed fixed.

| Image tag | Pre-H2 bundle SHA-256 | H2 bundle SHA-256 | Rebuilt Docker image ID |
| --- | --- | --- | --- |
| `schemashield-validation:m3` | `0f950754731ce15a52c37936925b546f753f6f88078491d1b4837cecfbd2f4b1` | `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` | `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` |
| `schemashield-validation:m6-holdout` | `904c3cd17bf74bacc5f2b900a57184e62133834429f9e4c7167e7eb9e3823729` | `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e` | `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07` |

Both old images rejected H2's bundle before adapter checks with exit 21, `test bundle hash mismatch`, and confirmed cleanup. The benchmark with those images exited 1. The first network-disabled build failed fetching a locked Linux wheel because that build step cache was unavailable for the selected network mode. Retrying the pinned Dockerfiles with normal build networking reused the cached locked dependency layer and rebuilt both tags. Validation containers continue to run with networking disabled. The real test against a deliberately changed workspace bundle also passed.

## Integrated evidence

| Check | Result |
| --- | --- |
| Default pytest | Exit 0. 262 passed, 5 opt-in cases skipped, 5.40 s. |
| Focused H1, launcher, API and dashboard | Exit 0. 37 passed in 3.23 s, including real SIGINT and SIGTERM cleanup and launcher restart. |
| Real Docker and Chromium | Exit 0. 5 passed, 0 skipped, 35.12 s. Three direct Docker tests, one Chromium lifecycle with Docker, and one Chromium rendering case with fixture validation outcomes. |
| Diagnostics-only, deterministic and paired local-model benchmarks | All exited 0. 28 scenarios and 24/24 scored classification and localization matches in each run. Labels stayed fixed. Deterministic repairs passed 2/2. Original canonical v2 output was 0/2. Unsafe acceptances were 0/6 and observed workspace mutations were 0/28. |
| Ruff, JavaScript and lock checks | Lint and format passed for 69 Python files. Node syntax check passed. Offline uv resolved 43 locked packages and checked 42 installed packages. Dependencies were compatible. |
| Source, Git and resource checks | Original hash and all five blueprint files matched the audit baseline. Git whitespace and integrity checks passed. The validation container list was empty. |

Actual Docker source checks all exited 0 and confirmed cleanup. With an Ollama-configured provider pointed at a reserved, unreachable loopback port, baseline performed four checks in 2,387 ms. Baseline and restored modes returned canonical v1 output and the expected v2 `KeyError("transaction_id")` for `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. Applied mode ran two checks in 1,633 ms and returned canonical v2 output for `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe`. Restored mode ran four checks in 2,352 ms. The real lifecycle recovered all 12 audit events after restart.

The paired benchmark JSON verified two genuine `proposed` outcomes from the already-cached `qwen3:8b` manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` with Ollama 0.34.2. Both generated 24 tokens, produced the exact deterministic candidate SHA-256 and passed all five Docker checks with exit 0 and confirmed cleanup. No new weights were downloaded.

| Case | Deterministic Docker | Ollama inference | Ollama Docker | Candidate SHA-256 |
| --- | ---: | ---: | ---: | --- |
| `payment-key-migration` | 3,097 ms | 5,859 ms | 3,340 ms | `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` |
| `receipt-key-with-untrusted-description` | 3,106 ms | 1,422 ms | 3,254 ms | `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303` |

Verification used Python 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Docker Engine 29.10.1 Linux ARM64, and the cached sandboxed Chromium on macOS ARM64. Both benchmark repair cases exercise the same narrowly supported key substitution. Hosted CI, independent H2 acceptance, publication and later hardening work remain open.

## Independent reproduction

Run in the repository root with Docker Desktop, the locked dev and browser extras, and cached Chromium. Use the cached model on the documented local Ollama endpoint for the optional inference run. Use a fresh disposable workspace for a manual run. [Browser setup](../../README.md#reproduce-the-browser-tests) · [Local model setup](../../README.md#optional-local-model)

```sh
unset PYTHONPATH SCHEMASHIELD_BROWSER SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h2_evidence=$(mktemp -d)
docker --context desktop-linux build --pull=false --platform linux/arm64 \
  --file Dockerfile.validation --tag schemashield-validation:m3 .
h2_holdout=$(.venv/bin/python -m schemashield.cli prepare-benchmark-holdout)
docker --context desktop-linux build --pull=false --platform linux/arm64 \
  --file "$h2_holdout/Dockerfile.validation" --tag schemashield-validation:m6-holdout "$h2_holdout"
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/integration/test_launcher_shutdown.py tests/integration/test_operator_authorization.py \
  tests/integration/test_m4_api.py tests/integration/test_m5_dashboard.py \
  tests/unit/test_m5_demo_workspace.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e \
  | tee "$h2_evidence/opt-in.log"
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h2_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h2_evidence/deterministic.json"
.venv/bin/python -m schemashield.cli benchmark --ollama > "$h2_evidence/ollama.json"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
shasum -a 256 demo/consumer/adapter.py
git diff --exit-code 71b5e161 -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md \
  IMPLEMENTATION_PLAN.md DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code a7cd5088 -- benchmarks/cases.json benchmarks/labels.json uv.lock
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
git status --short --branch
```

Verify the genuine inference evidence directly. The benchmark CLI exit covers the deterministic gate.

```sh
.venv/bin/python - "$h2_evidence/ollama.json" <<'PY'
import json
import sys
from pathlib import Path

from schemashield._validation_bundle import TEST_NAMES
from schemashield.local_model import MODEL_DIGEST

report = json.loads(Path(sys.argv[1]).read_text())
model = report["metrics"]["local_model"]
assert model["inference_outcomes"] == {"proposed": 2}
assert model["docker_validated_repairs"]["numerator"] == 2
assert model["docker_validated_repairs"]["denominator"] == 2
cases = [case for case in report["cases"] if "ollama" in case]
assert len(cases) == 2
for case in cases:
    inference, = case["ollama"]["inference"]
    assert inference["status"] == "proposed" and inference["model_digest"] == MODEL_DIGEST
    assert inference["generated_tokens"] > 0
    attempt, = case["ollama"]["attempts"]
    expected = case["deterministic"]["attempts"][0]["candidate"]["candidate_sha256"]
    receipt = attempt["validation"]
    assert receipt["candidate_sha256"] == attempt["candidate"]["candidate_sha256"] == expected
    assert receipt["mode"] == "candidate" and receipt["status"] == "passed"
    assert receipt["exit_code"] == 0 and receipt["cleanup_confirmed"] is True
    assert tuple(test["name"] for test in receipt["tests"]) == TEST_NAMES
    assert all(test["passed"] for test in receipt["tests"])
    print(case["id"], inference["duration_ms"], inference["generated_tokens"], expected)
PY
```

Inspect `M4_EVIDENCE=` in the opt-in transcript for the actual baseline, applied and restored results and the audit timeline. For stale-bundle reproduction with the current tag, run `SCHEMASHIELD_REAL_DOCKER=1 .venv/bin/python -m pytest -q tests/e2e/test_m3_docker.py -k rejects_stale_test_bundle`. When starting with the actual pre-H2 tags still installed, run the standalone benchmark before rebuilding. Both eligible attempts should show exit 21, the bundle mismatch, zero tests, and confirmed cleanup.

## H2.1 remediation

The independent H2 verdict was **CONDITIONAL PASS — specified remediation required**. H2.1 addresses the remaining medium-severity A-01 and A-03 findings. Its local verification is recorded below. The independent H2.1 review resolved A-01 and retained a conditional pass for A-03 after reproducing two additional unreachable repair sites. See the [H2.2 remediation](#h22-remediation). Independent H2 acceptance is pending.

| Review counterexample | Result on H2 commit `6167a30` | Result after H2.1 |
| --- | --- | --- |
| Operation `tags` supplied as an object | Loaded with zero issues | `/tags: expected an array` |
| `externalDocs.url` supplied as a number | Loaded with zero issues | `/externalDocs/url: expected a string` |
| Local reference to Example Object with numeric `summary` | Loaded with zero issues | `/components/examples/Bad/summary: expected a string` |
| `payload["transaction_id"]` only in a function-local annotation at line 18 | Observed. Planner and AST policy accepted a replacement with identical compiled instructions, constants, and names. | `unknown` with `no_literal_match`. Planner refuses the repair. |
| Client call and subscript after a direct `return` | Observed at line 19. Planner and AST policy accepted an edit with identical compiled instructions, constants, and names. | `unknown` with `no_literal_match`. Planner refuses the repair. |

### Metadata validation

The graph preflight verified the pointer and target slot. Operation normalization and Example Object handling previously let recognized metadata through without checking its shape. Normalization now validates operation tags as an array of strings. At the document, operation, schema and Tag Object locations it checks External Documentation Objects for a required string `url` and optional string `description`. It also checks adjacent document tags and Info, Contact and License metadata. One Example Object reader resolves the local reference and validates `summary`, `description`, and `externalValue` as optional strings. It rejects `value` combined with `externalValue`, and media objects reject combined `example` and `examples`. Unsupported keywords in recognized metadata yield diagnostics.

Example payloads remain arbitrary bounded JSON, including nested keys named `summary`, `description`, `externalValue`, or `$ref`. URL fields are opaque strings to the loader. Unsupported OpenAPI branches still require review. The installed `openapi-spec-validator` 0.9.0 corroborated the three malformed fixtures and accepted a representative document with inline and locally referenced example metadata. No runtime dependency was added. [Implementation](../../src/schemashield/contracts.py#L275) · [Regressions](../../tests/unit/test_contracts.py#L377) · [OpenAPI 3.0.3 Example Object](https://spec.openapis.org/oas/v3.0.3.html#example-object)

### Executable expression evidence

The previous scanner walked an entire annotated statement, including its unevaluated annotation, and continued scanning a function after a terminal statement. It could therefore rebuild provenance in dead code or attach provenance to a purely syntactic annotation. The analysis now visits the RHS and target of a function-local annotated assignment. A receiver or index in a complex target can still be evaluated, so matching reads there remain unverified. A direct `return`, `raise`, `break`, or `continue` ends its own statement list. An if statement propagates an exit when its statically selected literal branch exits or both branches exit. A terminating finally block also propagates its exit. A return in one conditional branch or in a nested function leaves the enclosing list available for conservative analysis. Literal short-circuit operands can also exclude unreachable reads within supported boolean expressions.

`Observed` means a potentially evaluated literal expression follows the supported straight-line source binding and the contract declares one response representation. It gives no guarantee about execution on every path. Nested and unsupported control flow retains conservative evidence and invalidates existing bindings. Scope and rebinding checks remain conservative even for syntactically present assignments. The production gate uses AST structure, exact source, trusted hints, and Docker evidence. Bytecode comparison was used only in the original review probe. The annotated RHS and the original line 18 adapter subscript both produced exact policy-eligible edits in regression tests. [Implementation](../../src/schemashield/impact.py#L234) · [Execution and block tests](../../tests/unit/test_impact.py#L284) · [Planner regressions](../../tests/unit/test_m3_repair.py#L384) · [Python annotated assignments](https://docs.python.org/3.12/reference/simple_stmts.html#annotated-assignment-statements)

### H2.1 focused reproduction

Run from the repository root in the existing locked environment. The test cases committed with H2.1 reproduce the behavior without the independent review's temporary script.

```sh
export PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/integration/test_provider_contracts.py \
  tests/integration/test_m2_diagnostics.py tests/unit/test_m6_benchmark.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_impact.py \
  tests/unit/test_m3_repair.py tests/integration/test_m2_diagnostics.py \
  tests/unit/test_m6_benchmark.py
set -o pipefail
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
```

The independent probe remains in the private review records. The test commands above use the tracked regression coverage.

For the integrated rerun, use the [independent reproduction commands above](#independent-reproduction) with the existing trusted images. The H2.1 changes are outside the bundle inputs, so a rebuild is unnecessary when the image and bundle identities match.

### H2.1 integrated verification

| Check | Exit | Measured result |
| --- | ---: | --- |
| Default pytest | 0 | 308 passed, five opt-in skips, 5.64 s. |
| Focused H2 pytest | 0 | 250 passed, 2.56 s, including the H2 contracts, provenance, repair, workflow and dashboard regressions. |
| H1 authorization and launcher pytest | 0 | 37 passed, 3.15 s, including real SIGINT and SIGTERM credential cleanup. |
| Docker and Chromium opt-ins | 0 | Five passed, zero skipped, 35.31 s. Real baseline, applied and restored checks passed and the lifecycle recovered 12 audit events. |
| Diagnostics-only, deterministic and paired benchmarks | 0 | Each exercised 28 cases with 24/24 classification and 24/24 localization matches. The real runs passed both deterministic repairs. Observed unsafe acceptances were 0/6, workspace mutations 0/28, and unrepaired canonical v2 output 0/2. |
| Direct Ollama JSON assertions | 0 | Both genuine cached proposals matched deterministic candidate hashes and passed all five candidate checks with exit 0 and confirmed cleanup. |
| Ruff, JavaScript, offline dependencies and Git | 0 | Ruff passed and 70 files were formatted. Node parsed the dashboard. uv resolved 43 locked packages and checked 42 installed packages. Git whitespace and integrity passed. |
| Original source, blueprints, benchmark data and trusted inputs | 0 | Original adapter, all five blueprints, benchmark inputs and labels, M2 snapshot and the trusted bundle input files matched their accepted baselines. Both current image IDs and recomputed bundle digests matched H2. The final validation container listing was empty. |

| Repair | Deterministic Docker | Ollama inference | Ollama Docker |
| --- | ---: | ---: | ---: |
| `payment-key-migration` | 3,140 ms | 5,839 ms | 3,222 ms |
| `receipt-key-with-untrusted-description` | 3,107 ms | 1,415 ms | 3,167 ms |

Ollama 0.34.2 reported 24 generated tokens for each proposal on cached `qwen3:8b` manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. The candidate digests were `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` and `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303`. The Docker runs used the H2 primary digest `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` and holdout digest `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e`. Both bundle identities were recomputed for this run. The existing images needed no rebuild.

## H2.2 remediation

The independent H2.1 review of `6b9b172391aa619418edc9b31d3d82bbb4ab6ecf` resolved A-01, A-02, A-04 and A-05. A-03 remained partially resolved. In both counterexamples, the scanner cleared its response bindings at a compound statement and then recovered fresh bindings in code with no path to evaluation. The policy checked the exact authorized literal edit against the observed location. It relied on the analyzer to establish that the location could execute.

| Disposable adapter | H2.1 | H2.2 |
| --- | --- | --- |
| `try: return None` with `finally: pass` before the client call | Observed line 22. Incident reached `PROPOSED` with a policy-verified edit. | Line 22 is `unknown` with `unresolved_reachability`. Incident reaches `NEEDS_REVIEW` without a candidate. |
| `while True: continue` before the client call | Observed line 20. Incident reached `PROPOSED` with a policy-verified edit. | Line 20 is `unknown` with `unresolved_reachability`. Incident reaches `NEEDS_REVIEW` without a candidate. |
| Original adapter and executable annotated RHS | Observed and eligible | Observed and policy-eligible at line 18. |

The original probes verified identical compiled function instructions, constants and names before and after each of the two unreachable edits. The H2.2 incident tests verified zero candidates, validation attempts and mutations and compared the bytes of each disposable source fixture. The analyzer uses AST only. The probes compile Python without running the modified adapters.

### Supported control flow and repair eligibility

| Summary | Supported analysis |
| --- | --- |
| Potential fallthrough | Ordinary and annotated assignments, augmented assignments, deletion, expression statements and `pass` can continue on normal completion. A literal condition selects its own `if` branch. A stable parameter truth test, its negation, or a simple identity test against a boolean or `None` can continue when its branch summaries establish potential fallthrough. Plain undecorated, parameterless, unannotated nested function definitions can continue after binding the helper. |
| Established block exit | Direct return, raise, break and continue end their statement list. A known selected branch that exits, an `if` with two exiting branches, and an exiting `finally` suite propagate that result. Nested function returns and exits within a loop body stay within their own scopes. |
| Unresolved reachability | Loops, exception handlers, context managers, unsupported condition shapes, and other unmodeled predecessors leave subsequent matches syntactic with `unknown` status. Lexically present yield syntax also disqualifies the function from observed reads. A loop that may break or be skipped, or a handler that could continue, receives `unresolved_reachability` rather than a claim that the later read is unreachable. |

Reachability and data origin are independent. Once reachability is unresolved, a later supported statement or freshly recognized client-to-JSON binding cannot restore observed status. A known exit still stops collection. Nested control-flow reads remain conservative. The lexical yield check also abstains for nested generator syntax.

An observed read requires a supported potential path and a verified origin. The expression grammar still matches an injected client's method on the registered path, a plain local response binding, a no-argument `.json()` binding, and a literal subscript or supported read-only getter. It recognizes the existing inert literal and collection expression shapes, supported short-circuit operands, and the response status check. Function-local annotation expressions remain excluded. Mutation, aliasing, uncertain side effects and ambiguous representations still prevent repair. Only a single unambiguous subscript with a trusted migration hint and all existing policy and validation gates can produce an applicable repair. Observed evidence makes no claim about execution on every runtime path.

Loops previously allowed some post-loop matches to be observed after fresh assignments. Those cases now retain the line and expression as `unknown`. The existing independent benchmark inputs and expected labels still match. The M2 diagnostic snapshot retains the original line 18 evidence. [Flow summary](../../src/schemashield/impact.py#L272) · [Reachability and origin in the scanner](../../src/schemashield/impact.py#L378) · [AST regression matrix](../../tests/unit/test_impact.py#L429) · [Planner regressions](../../tests/unit/test_m3_repair.py#L400)

### H2.2 reproduction

Run from the repository root with the existing locked environment. Use a temporary directory for the benchmark JSON. The integrated commands in the [verification section](#independent-reproduction) also apply to H2.2. Reuse the existing images after verifying their identities.

```sh
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h22_evidence=$(mktemp -d)
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_impact.py \
  tests/unit/test_m3_repair.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py \
  tests/integration/test_m5_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h22_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h22_evidence/deterministic.json"
.venv/bin/python -m schemashield.cli benchmark --ollama > "$h22_evidence/ollama.json"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
shasum -a 256 demo/consumer/adapter.py
```

Run the [direct model JSON assertions](#independent-reproduction) with the H2.2 `ollama.json` path. The benchmark exit code covers the deterministic gate. The before-and-after probes and raw outputs are retained privately. The permanent AST, planner and incident regressions cover the counterexamples without those temporary files.

### H2.2 verification results

| Check | Exit | Actual result |
| --- | ---: | --- |
| Initial focused tests on H2.1 | 1 | 20 failed and 136 passed after adding the initial permanent control-flow regressions. Both independent cases reproduced `PROPOSED`. |
| Final focused AST, planner, incident, benchmark, and M2 tests | 0 | 161 passed. Tests cover direct exits, terminal `finally`, unsupported try and loop forms, nested exits, ordinary conditional continuation, sticky reachability, and the original adapter. |
| Default pytest | 0 | 328 passed, five opt-in skips, 5.77 s. |
| Focused H2 and H1 pytest | 0 | 270 H2 tests passed in 2.73 s. 37 H1 tests passed in 3.14 s, including real SIGINT and SIGTERM cleanup. |
| Real Docker and Chromium opt-ins | 0 | All five passed, zero skips, 36.23 s. The lifecycle recovered 12 audit events. Baseline, candidate, applied, and restored checks passed. |
| Diagnostics-only, deterministic, and paired benchmark runs | 0 | All 28 scenarios ran with 24/24 classification and localization matches. All 24 diagnostic payloads and all 28 benchmark statuses matched H2.1. The real runs passed both deterministic repairs. Observed unsafe acceptances were 0/6 and workspace mutations 0/28. |
| Direct Ollama evidence checks | 0 | Two genuine `proposed` outcomes with 24 tokens each and the expected pinned manifest. Candidate hashes matched the deterministic hashes, and all five candidate tests passed with exit 0 and confirmed cleanup. |
| Ruff, JavaScript, offline uv, and Git | 0 | Ruff passed and 70 Python files were formatted. Node parsed the dashboard. uv resolved 43 locked packages and checked 42 installed packages. Git whitespace and integrity checks passed. |
| Input and resource integrity | 0 | Original adapter, all five blueprints, M2 capture, and benchmark inputs and labels matched their baselines. Both bundle inputs and recomputed identities matched H2. The existing images were reused and no validation containers remained. |

| Case | Deterministic Docker | Ollama inference | Ollama Docker |
| --- | ---: | ---: | ---: |
| `payment-key-migration` | 3,110 ms | 5,652 ms | 3,230 ms |
| `receipt-key-with-untrusted-description` | 3,083 ms | 1,401 ms | 3,215 ms |

The real Ollama runs used Ollama 0.34.2 and cached Qwen3 8B manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. The candidate digests remained `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` and `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303`. The primary and holdout bundle digests were independently recomputed as `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` and `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e`. The original adapter remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`.

H2.2 verification covers the declared synthetic repair grammar. Branch outcomes, iterator exhaustion, and application behavior outside that grammar remain unresolved. Hosted CI was outside this local rerun. Independent H2 acceptance remains pending.

## H2.3 remediation

### Acceptance matrix frozen before the analyzer change

The independent H2.2 review retained a conditional pass for A-03. Against H2.2 commit `2496b0b56c4091ea35044fad6d48ebd2f5727027`, disposable copies with either `1 / 0` or `unused = 1 / 0` before the registered call reported an observed subscript at line 19. The incident reached `PROPOSED` and the edit passed candidate policy. No validation attempt or source mutation occurred. The probe compiled the fixture syntax and left the adapters unexecuted.

| Pattern | Expected H2.3 outcome | Regression coverage |
| --- | --- | --- |
| Standalone `1 / 0` and assignment `unused = 1 / 0` before the request | Unknown reachability. CLI and incident abstain before proposal generation, with zero candidates, validation attempts, or mutations. Forged observed evidence is rejected on reinspection. | AST, planner, CLI, incident |
| Evaluated annotated RHS or arithmetic at any evaluated depth, including a dictionary value | Unknown reachability for subsequent reads. A literal read inside an unsupported expression is itself unknown. | AST |
| Arbitrary call, unproven bare name, unsupported assignment or target including an annotation-only subscript target | Unknown reachability. Subsequent fresh request and JSON bindings do not restore eligibility. | AST |
| Deferred lambda or generator body | A matching read may be reported as unknown. | AST |
| Literal short circuit | A skipped read supplies no evidence. An unsupported skipped expression does not block a later eligible read. | AST |
| Return, raise, or proved conditional exit | A later unreachable read supplies no evidence. Break and continue terminate only their own block. | Existing AST and planner controls |
| Try-return-finally-pass, infinite loop, or unresolved paths followed by fresh bindings | Unknown reachability and no repair. | Existing AST, planner and incident controls |
| Mutation or alias escape, or nonunique status/media representation | Unknown and ineligible. A possible mutation or escape now also carries unresolved reachability forward. | Existing AST and planner controls |
| Nested function with evaluated defaults, decorators, or signature annotation | Unknown reachability. Plain parameterless helper with no evaluated definition syntax may be skipped without evaluating its body. | AST |
| Sync and awaited async request followed by synchronous JSON binding | Eligible literal read on the tracked payload. An unawaited async request or awaited JSON result cannot establish the chain. | AST |
| `pass`, function-local name annotation, constant/container assignment, known local name, and simple parameter/literal condition | An eligible subsequent literal read is preserved. | AST |
| Original adapter and executable annotated assignment RHS | One eligible literal subscript. The authorized edit changes the key alone. | Existing planner controls |
| Both benchmark repairs | Remain policy eligible and pass deterministic and cached Ollama Docker validation. | Benchmark and real Docker |

A diagnostic can be observed while remaining outside the planner's edit contract, as with a supported literal dictionary getter. Eligibility throughout the matrix also assumes the existing single-site, unique-representation and trusted migration gates.

### H2.3 supported grammar

H2.2 cleared provenance after unknown expressions but still granted fallthrough from the enclosing statement type. A fresh request could rebuild provenance along that path. H2.3 uses recursive expression checks to admit both linear continuation and observed evidence. Once a statement makes reachability unresolved, later bindings can record a new syntactic request chain but cannot restore eligibility. The planner independently reapplies the analyzer to the registered source bytes and compares the resulting evidence and digest. [Flow and expression grammar](../../src/schemashield/impact.py) · [Planner source reinspection](../../src/schemashield/repair.py)

| Scope | Allowed forms |
| --- | --- |
| Straight-line statements | Assignment or annotated assignment with one plain local name and a supported RHS. Expression statements and the value of a return use the same expression grammar. A bare return is supported. Assignments to lexically declared global or nonlocal names are outside the local binding rule. |
| Inert statements | `pass` and a bare function-local name annotation. A local annotation is unevaluated even when the assignment RHS is evaluated. Attribute, subscript, destructuring, chained and augmented assignment targets are outside the grammar. |
| Request and payload binding | A registered method with one exact path argument, either a string literal or a uniquely assigned module string constant that is unshadowed in the function. The receiver must be a stable named parameter. A sync function uses a direct request, and an async function awaits the request. A subsequent plain local assignment can bind the result of a direct, zero-argument `.json()` on the tracked response. Provenance requires a single lexical binding for the response and payload names. |
| Values | AST constants, a known ordinary name, tuples and lists of supported values, and dictionaries with constant keys and supported values. Known names come from stable explicit parameters, unshadowed module string constants, or supported earlier local bindings. Bare tracked response and payload names cannot be copied or placed in containers. |
| Response and JSON operations | Zero-argument `.raise_for_status()` on a tracked response. String-literal subscripts on a tracked payload and nested string-literal subscript paths. A literal-key `.get()` on the payload or a nested path can take one supported default and supplies diagnostic evidence only. Boolean `and` and `or` accept constants and literal subscripts, excluding suffixes skipped by a literal short circuit. |
| Conditional blocks | A constant selects its branch. A stable parameter, a single `not` of a supported parameter test, or a parameter identity comparison with `None` or a boolean allows continuation if both branch summaries are supported and at least one falls through. The summaries recurse through these control forms and inert statements. Ordinary assignments and expressions inside branches do not establish continuation. There is no branch provenance join or observed evidence from a nested body. |
| Block exits | Return, raise, break and continue stop their own sibling block. Two branches that both exit imply no continuation even when the condition is otherwise outside the grammar. A provably terminal `finally` also stops continuation. Remaining try forms and all loops are unresolved. |
| Nested definitions | Sync or async definitions with no parameters, decorators, return annotation or type parameters can fall through. A nested body is deferred. Default arguments, decorated definitions and other nested signature syntax are outside the supported forms. |

The grammar starts on entry to a module-level callable and assumes the intended HTTP client interface, ordinary truth testing of parameters used as conditions, decoded JSON, and normal completion of modeled operations. An HTTP request, JSON decoder, or dictionary access can still raise. The analyzer does not import or execute an adapter, model module initialization or invocation, predict exception behavior, or infer user-defined types or alternate execution paths. Unrecognized expressions remain outside the grammar even when they would usually complete, such as `2 + 3`.

Diagnostic discovery walks more syntax than the eligibility grammar so a matching literal can retain its line and expression as `unknown`. It excludes function-local annotations, literal short-circuit suffixes, and statements after a proved exit in their block. A read inside an unsupported expression may retain `unverified_response_origin`. A read after an unsupported predecessor carries `unresolved_reachability`. Seven existing nonbenchmark mutation and alias variants now use that latter reason for the later literal, with the same `unknown` status and expression. They cover a subscript store, a payload alias followed by a store, `.update()`, `.pop()`, a helper that receives the payload, a helper with no arguments, and a conditional store. Their operations cannot establish supported continuation, even when a fresh response binding follows. Ambiguous status or media remains ineligible. The M2 snapshot and all benchmark diagnostic payloads match H2.2.

### H2.3 results

| Counterexample | H2.2 before change | H2.3 verified result |
| --- | --- | --- |
| `1 / 0` before the request | Line 19 observed. Incident `PROPOSED`, one policy-verified candidate, zero validation attempts, zero mutations. | Line 19 unknown with `unresolved_reachability`. Planner rejects normally and by source reinspection after relabeling as observed. Incident `NEEDS_REVIEW` and CLI `needs_review` with exit 1. |
| `unused = 1 / 0` before the request | Line 19 observed. Incident `PROPOSED`, one policy-verified candidate, zero validation attempts, zero mutations. | Line 19 unknown with `unresolved_reachability`. Planner rejects normally and by source reinspection after relabeling as observed. Incident `NEEDS_REVIEW` and CLI `needs_review` with exit 1. |

Both corrected paths left fixture bytes unchanged and produced zero candidates, provider calls, validation attempts and mutations. CLI and incident tripwires counted provider and runner calls. The standalone CLI subprocess with the real Ollama provider produced an empty inference list. The original and executable annotated RHS both remained eligible at line 18. All cases in the frozen matrix passed their post-change checks.

| Check | Exit | Actual result |
| --- | ---: | --- |
| Frozen controls on the H2.2 baseline | 1 | Initial focused run before editing the analyzer had 16 failed and 169 passed. The final frozen cases copied onto a disposable H2.2 archive had 16 failed, 13 passed and 157 deselected. |
| Focused AST, planner, incident, benchmark, and M2 | 0 | 188 passed in 2.40 s. Both earlier try and infinite-loop counterexamples still abstain. |
| Default pytest | 0 | 355 passed and five opt-in skips in 6.41 s. |
| Focused H2 and H1 pytest | 0 | 297 H2 checks passed in 2.96 s. 37 H1 checks passed in 3.16 s. |
| Real Docker and Chromium | 0 | Five passed in 36.78 s. Baseline, candidate, applied and restored checks passed, with 12 audit events recovered after restart. |
| Three benchmark runs | 0 | Each ran 28 scenarios, with 24/24 classification, 24/24 localization, 0/6 unsafe acceptances, and 0/28 workspace mutations. The 24 diagnostic payloads and 28 outcomes per mode matched the H2.2 results. Both real runs had 2/2 deterministic repairs and 0/2 unrepaired adapters producing canonical v2 output. |
| Direct Ollama inference and Docker receipt checks | 0 | Two proposed outcomes with 24 generated tokens each. Both validated with the same candidate bytes as deterministic, five passing tests per candidate, validation exit 0 and confirmed cleanup. |
| Ruff, Node, offline uv and Git | 0 | Ruff lint passed and 70 Python files were already formatted. JavaScript syntax passed. uv resolved 43 locked packages, checked 42 installed packages and reported no changes. Git integrity and whitespace checks passed. |
| Snapshot and input integrity | 0 | M2 snapshot matched exactly. Original source, five blueprints, benchmark inputs and labels, lockfile, and trusted validation inputs matched their baselines. Both recomputed bundles and pre/post cached image IDs matched. No validation containers remained. |

| Case | Standalone deterministic Docker | Paired deterministic Docker | Cached Ollama inference | Ollama Docker |
| --- | ---: | ---: | ---: | ---: |
| `payment-key-migration` | 3,097 ms | 3,088 ms | 6,386 ms | 3,374 ms |
| `receipt-key-with-untrusted-description` | 3,087 ms | 3,311 ms | 1,453 ms | 3,202 ms |

The run used Python 3.12.2, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, cached Chromium, and the existing Linux ARM64 Docker images. The model was Ollama 0.34.2 with cached Qwen3 8B manifest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. Candidate SHA-256 values were `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` and `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303`. The original adapter remained `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`.

| Trusted image | Recomputed validation bundle SHA-256 | Existing image ID |
| --- | --- | --- |
| `schemashield-validation:m3` | `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` | `sha256:305469fbd00e84f6a24d34acf1adfb6b7643d0da1374524ec2c5f83673096258` |
| `schemashield-validation:m6-holdout` | `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e` | `sha256:4e3a27b7f0604f14f0052f6bbc01b5954507db5d89ef2aaf0eda7d384e795e07` |

Hosted CI was outside this local rerun. Independent H2 acceptance remains pending.

### H2.3 independent verification

Run from the repository root with the locked environment and existing trusted images. The focused tests exercise the statement matrix, both historical and new counterexamples, forged diagnostics, and provider and runner tripwires through the CLI and incident entry points.

```sh
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h23_evidence=$(mktemp -d)
.venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/unit/test_impact.py \
  tests/unit/test_m3_repair.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py \
  tests/integration/test_m5_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e \
  | tee "$h23_evidence/opt-in.log"
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h23_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h23_evidence/deterministic.json"
.venv/bin/python -m schemashield.cli benchmark --ollama > "$h23_evidence/ollama.json"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
shasum -a 256 demo/consumer/adapter.py
git diff --exit-code 71b5e161 -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md IMPLEMENTATION_PLAN.md \
  DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code a7cd5088 -- benchmarks/cases.json benchmarks/labels.json uv.lock
git diff --exit-code 2496b0b -- Dockerfile.validation validation src/schemashield/_validation_bundle.py \
  demo benchmarks uv.lock docs/m2-demo.json
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
git status --short --branch
```

Use `"$h23_evidence/ollama.json"` as the path for the [direct Ollama JSON assertions](#independent-reproduction). For source bundle verification, recompute both identities in a temporary fixture copy.

```sh
.venv/bin/python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory

from schemashield._validation_bundle import bundle_sha256
from schemashield.benchmark_fixtures import prepare_holdout
from schemashield.demo_workspace import copy_fixture

repo = Path.cwd()
assert bundle_sha256(repo) == "842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad"
with TemporaryDirectory() as directory:
    fixture = Path(directory)
    copy_fixture(repo, fixture)
    assert bundle_sha256(prepare_holdout(fixture)) == "8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e"
PY
```

The local transcripts, subprocess CLI JSON and direct receipt assertions are retained privately. The permanent test suite and commands above can be run without those transcripts.

## H2.4 Boolean operand eligibility

### Extension to the frozen acceptance matrix

The independent H2.3 review retained a conditional pass for A-03. The following cases were added to the H2.3 matrix before editing the analyzer. The original matrix still applies.

| Pattern | Expected H2.4 result |
| --- | --- |
| `alias = payload` | The later matching read has unresolved reachability. |
| `alias = False or payload`, `alias = True and payload`, `alias = payload or False`, and `alias = payload and True` | The bare payload is an unsupported evaluated operand in either position. The later read has unresolved reachability. |
| `False or (True and payload)` | The evaluated nested Boolean expression is outside the grammar. The later read has unresolved reachability. |
| `True and payload` alias followed by fresh request and JSON bindings | The fresh chain cannot restore repair eligibility. |
| `payload or payload["transaction_id"]` in the original return | The fallback is at most unknown diagnostic evidence. It cannot support a repair or become eligible through forged observed evidence. |
| Constant Boolean operands, literal-key subscripts in either position, and a nested literal-key path | Supported continuation and matching literal reads remain eligible. |
| `True or payload`, `False and payload`, and a literal short circuit that skips a matching subscript | Skipped syntax leaves continuation eligible. A skipped matching read supplies no evidence. |
| Original and executable annotated RHS at line 18, and both benchmark repairs | Remain eligible. Both benchmark candidates still pass deterministic Docker validation. |

The three independent counterexamples must reach incident `NEEDS_REVIEW` and CLI `needs_review` with zero candidates, provider calls, validation-runner calls, and mutations. Planner source reinspection must reject a relabeled observed result for each.

### Correction and evidence

The Boolean operand check reused the payload path helper. That helper correctly accepts a bare tracked name as a structural root, which also let the bare name pass as an evaluated Boolean value. The Boolean rule now requires `ast.Constant` or `ast.Subscript` before checking a subscript's recursive literal-key path. The other helper callers use it for an actual subscript, its recursive base, or a supported `.get()` receiver. The literal short-circuit walker still excludes operands Python skips. Unsupported evaluated operands fail the same check for fallthrough and observed evidence. Fresh response bindings preserve unresolved reachability. [Operand and path checks](../../src/schemashield/impact.py#L201)

| Fixture | H2.3 baseline | H2.4 verified |
| --- | --- | --- |
| `alias = False or payload` | Line 19 observed. | Line 19 unknown with `unresolved_reachability`. |
| `alias = True and payload` followed by a fresh request and JSON binding | Line 21 observed. | Line 21 unknown with `unresolved_reachability`. |
| `payload or payload["transaction_id"]` in the return | Line 18 fallback observed. | Line 18 unknown with `unverified_response_origin`. |

Before the fix, each incident reached `PROPOSED` with one policy-verified candidate, one provider call, zero validation attempts, and zero mutations. In a separate CLI workflow probe the mocked validation runner received one call per case. After the fix, each incident reached `NEEDS_REVIEW` and the real CLI entry returned `needs_review` with exit 1 and no inference. Provider and runner tripwires recorded zero calls for both entry points. Fixtures were byte-identical after each probe. Forging the status, reason, and evidence text to match an observed finding with the current source hash still failed planner source reinspection. Fixture source was compiled for syntax during the probes. [AST extension](../../tests/unit/test_impact.py#L620) · [Planner, CLI and incident regression](../../tests/unit/test_m3_repair.py#L447)

| Verification | Exit | Actual result |
| --- | ---: | --- |
| Focused baseline after adding regressions | 1 | 7 failed and 195 passed against H2.3. |
| Focused AST, planner, incident, benchmark and M2 | 0 | 204 passed in 3.28 s. Every extension case passed, including the historical A-03 controls and the original and annotated RHS positives. |
| Default pytest | 0 | 371 passed and five opt-in skips in 6.24 s. |
| Focused H2 and H1 | 0 | 313 H2 tests passed in 3.49 s. 37 H1 tests passed in 3.28 s. |
| Real Docker and Chromium | 0 | All five passed in 35.68 s. Baseline, candidate, applied and restored checks passed, with 12 audit events recovered after restart. |
| Diagnostics-only and deterministic benchmarks | 0 | Each ran 28 scenarios. All 28 outcomes and all 24 diagnostic payloads per mode matched H2.3. Both runs scored 24/24 classification, 24/24 localization, 0/6 unsafe acceptances and 0/28 mutations. Both deterministic repairs passed all five Docker checks, with the same candidate hashes as H2.3 and confirmed cleanup. |
| Snapshot, quality and offline environment | 0 | The M2 diagnostic matched byte for byte. Ruff passed for 70 Python files and Node parsed the dashboard. uv resolved 43 locked packages and checked 42 installed packages. |
| Git and trusted inputs | 0 | Git integrity and whitespace passed. The five original blueprints, original adapter, benchmarks, lockfile and harness inputs matched. Both trusted bundles recomputed exactly, both cached image IDs matched their H2.3 IDs before and after, and the validation container listing was empty. |

The deterministic Docker times were 3,140 ms for `payment-key-migration` and 3,129 ms for `receipt-key-with-untrusted-description`. The candidate SHA-256 values were `72b9fe349e9c3f80f4662c9fc80a1b2a50dfdaa7804f387149280a7667042dfe` and `30a1d5307a1d8c0427ef26ee7b0fbc714b8a0426fb6c0de0c64afc21d822e303`. The original adapter SHA-256 was `d3fae074cc35f69932f3016fce7f51b78230f10cd371a569f14369968c64761d`. The recomputed primary and holdout bundle SHA-256 values were `842b1aac9666dac914bf7a8f3f138e65ebb63070bb40708e44d208f8bdbb7dad` and `8096af23d8cfbd58e7e3fcd052d2b0fef0b7c4813097e775a5ba2a67f8ca035e`.

This implementation run used the locked Python 3.12.2 environment, uv 0.11.23, Ruff 0.17.6, Node 24.14.1, Docker Engine 29.10.1, and cached Chromium. The paired genuine Ollama benchmark is deferred to independent acceptance. The prior H2.3 model receipts are historical. Independent H2 acceptance remains pending.

### H2.4 independent verification

Run from the repository root with the locked environment and existing trusted images. The focused suite includes the original and extended matrix, historical A-03 cases, and the three new planner, CLI and incident tripwires.

```sh
unset PYTHONPATH SCHEMASHIELD_REAL_DOCKER SCHEMASHIELD_BROWSER SCHEMASHIELD_SCREENSHOT_DIR
export PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$PWD/.schemashield/browsers"
set -o pipefail
h24_evidence=$(mktemp -d)
.venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/unit/test_impact.py \
  tests/unit/test_m3_repair.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_contracts.py \
  tests/unit/test_comparison.py tests/unit/test_impact.py tests/unit/test_m3_repair.py \
  tests/unit/test_m3_validation.py tests/unit/test_m4_incidents.py \
  tests/unit/test_m6_benchmark.py tests/integration/test_m2_diagnostics.py \
  tests/integration/test_m5_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider tests/integration/test_launcher_shutdown.py \
  tests/integration/test_operator_authorization.py tests/integration/test_m4_api.py \
  tests/integration/test_m5_dashboard.py tests/unit/test_m5_demo_workspace.py
docker --context desktop-linux image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
  schemashield-validation:m3 schemashield-validation:m6-holdout
SCHEMASHIELD_REAL_DOCKER=1 SCHEMASHIELD_BROWSER=1 \
  .venv/bin/python -m pytest -q -rs -s -p no:cacheprovider tests/e2e \
  | tee "$h24_evidence/opt-in.log"
.venv/bin/python -m schemashield.cli analyze payment-id-rename | diff -u docs/m2-demo.json -
.venv/bin/python -m schemashield.cli benchmark --diagnostics-only > "$h24_evidence/diagnostics.json"
.venv/bin/python -m schemashield.cli benchmark > "$h24_evidence/deterministic.json"
.venv/bin/python -m ruff check --no-cache .
.venv/bin/python -m ruff format --check --no-cache .
node --check src/schemashield/dashboard_assets/dashboard.js
uv lock --check --offline --no-python-downloads --no-cache
uv sync --check --offline --locked --extra dev --extra browser --python 3.12.2 --no-python-downloads --no-cache
uv pip check --python .venv/bin/python --offline --no-cache
docker --context desktop-linux container ls --all --filter name=schemashield-m3- --format '{{.Names}} {{.Status}}'
shasum -a 256 demo/consumer/adapter.py
git diff --exit-code 71b5e161 -- AGENTS.md PROJECT_SPEC.md ARCHITECTURE.md IMPLEMENTATION_PLAN.md \
  DEFINITION_OF_DONE.md demo/consumer/adapter.py
git diff --exit-code a7cd5088 -- benchmarks/cases.json benchmarks/labels.json uv.lock
git diff --exit-code 89f7d90 -- Dockerfile.validation validation src/schemashield/_validation_bundle.py \
  demo benchmarks uv.lock docs/m2-demo.json
git diff --check
git diff-tree --check HEAD
git fsck --no-dangling
git status --short --branch
```

Use the [bundle recomputation commands](#h23-independent-verification) to verify the primary and holdout digests. For independent paired verification, run `.venv/bin/python -m schemashield.cli benchmark --ollama > "$h24_evidence/ollama.json"` with the cached model and use that file for the [direct model assertions](#independent-reproduction). The H2.4 implementation transcripts and raw checks are in the private verification records.
