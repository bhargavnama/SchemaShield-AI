# Architecture — proposed

## Components and flow
```mermaid
flowchart TD
 A[Local versioned contracts] --> B[Semantic comparator]
 B --> C[AST impact analyzer]
 C --> D[Bounded repair planner]
 D --> E[Policy gate]
 E --> F[Isolated test runner]
 F --> G[Human approval]
 G --> H[Transactional apply / rollback]
 B --> I[(SQLite audit)]
 F --> I
 H --> I
 I --> J[FastAPI and local dashboard]
```
Python modules: contracts (parse/normalize/compare), impact (AST visitor + registry), repair (provider protocol, deterministic planner, optional LLM), policy (path/hash/edit verification), validation (container runner), incidents (state machine), storage (sqlite3 transactions), api (FastAPI routes/Pydantic), dashboard (static templates), cli (demo/benchmark). Use dependency injection for test doubles; real demo uses actual comparator and runner. No LangGraph dependency required: explicit persisted state machine is easier to audit.

## Repository layout
`src/schemashield/` modules above; `demo/providers/` versioned FastAPI fixtures and contracts; `demo/consumer/` canonical adapter and operation registry; `fixtures/` labeled scenarios and trusted hints; `tests/unit/`, `tests/integration/`, `tests/e2e/`; `benchmarks/`; `docs/`; `Dockerfile.validation`; `pyproject.toml`; reproducible dependency lock; `.github/workflows/ci.yml`; `README.md`, `PROGRESS.md`, `DECISIONS.md`. Runtime DB and candidate snapshots in ignored `.schemashield/` directory. Never expose arbitrary filesystem paths through API.

## Algorithm and state
Normalize supported local schema references with cycle/depth limits. Map operations and properties by stable keys; compare required sets, types and field presence. Return stable change IDs and JSON pointers. Unsupported constructs yield explicit UNKNOWN. Match affected adapter with registry and AST literal access; use trusted migration hint or decline ambiguous rename. Build exact edit with source hash and expected old text, reparse AST and enforce only permitted literal-key substitutions or explicitly reviewed narrowly supported transformation. No arbitrary generated Python execution. Candidate validation runs immutable test bundle in disposable Docker container, no network, non-root, read-only root and test mounts, temporary writable scratch, dropped capabilities, no host secrets/socket, limited CPU/memory/pids/time; fixed command, no model-provided arguments. Keep fixtures and tests out of writable candidate scope. Capture exit status, duration and bounded logs. If isolation unavailable, fail closed.

State transitions: DETECTED -> ANALYZED -> PROPOSED -> VALIDATING -> AWAITING_APPROVAL -> APPLIED -> ROLLED_BACK. VALIDATING may return to PROPOSED once or end FAILED; ANALYZED may end NEEDS_REVIEW or NO_ACTION; AWAITING_APPROVAL may end REJECTED or STALE. Invalid transitions return 409. Persist attempts and state before external work; on restart interrupted validation becomes FAILED with evidence and explicit rerun as new incident. No auto-approval. Use atomic file replacement plus SQLite intent journal; record before/after hashes and original bytes before apply, reconcile interrupted writes by comparing actual hashes; unknown state requires manual review. Serialize mutations with workspace lock. Rollback checks applied hash and restores saved bytes. Validate path containment, reject symlinks and traversal, and hash source/contract again immediately before mutation.

## Data model
Incident(id UUID, scenario_id, old_hash, new_hash, state, attempts, created_at, updated_at, version); Change(id, incident_id, operation, json_pointer, classification, evidence_json); Impact(id, change_id, relative_path, line, reason, confidence); Candidate(id, incident_id, source_hash, contract_hash, candidate_hash, diff, snapshot_ref, attempt); Validation(id, candidate_id, passed, exit_code, duration_ms, log, test_bundle_hash); Approval(id, candidate_id, decision, candidate_hash, actor_label, created_at); Event(id, incident_id, sequence, event_type, payload_json, created_at); Mutation(intent_id, candidate_id, original_snapshot, before_hash, after_hash, status). Foreign keys enabled; UTC timestamps; transaction boundaries on state updates; schema version migrations. Local actor label not enterprise authentication.

## API contract
GET /health -> status; GET /scenarios -> IDs and labels; POST /incidents {scenario_id} -> 201 incident; GET /incidents and GET /incidents/{id} -> incident plus evidence; POST /incidents/{id}/analyze -> changes and impacts; POST /incidents/{id}/propose -> candidate or review state; POST /incidents/{id}/validate -> validation result (bounded synchronous MVP); POST /incidents/{id}/decision {candidate_hash, decision, expected_version} -> state; POST /incidents/{id}/apply {candidate_hash, expected_version} -> state; POST /incidents/{id}/rollback {expected_version} -> state; GET /incidents/{id}/events -> audit; GET / -> dashboard. Approval and apply separate, approved decision recorded in AWAITING_APPROVAL until applied; rejection terminal. 404 unknown IDs, 422 invalid payload, 409 stale/illegal transitions, 503 unavailable isolation. No arbitrary URLs or paths in request. Bind 127.0.0.1, validate Host/Origin for mutations, use per-session CSRF token for browser requests, no permissive CORS, escape displayed logs and diffs. Structured logs with incident ID; do not log secrets or raw model credentials.
