# SchemaShield — project specification
Version 1.0 | Proposed design, not implemented or tested.

## Problem and scope
External API contract changes can break dependent applications. Build a local-first, human-supervised repair agent for a synthetic payments integration. Target backend engineers and integration maintainers. Demonstrate detection, impact localization, bounded repair, validation, approval and rollback as one reproducible workflow. Differentiation is the closed-loop workflow and measured safety, not a claim of market novelty.

## Requirements
- R1: Load versioned local OpenAPI 3.0 JSON contracts, validate supported schema subset and identify contract versions by SHA-256. Reject remote references and malformed input; report unsupported constructs explicitly.
- R2: Compare operations by method/path and responses by status/media type. Detect removed operations, removed response fields, added required request fields, changed primitive types and compatible additions. Do not infer renames from similarity alone. Classify structural changes separately from observed consumer impact; optional field removal may still break a consumer. Unknown cases require review.
- R3: Locate affected code using Python AST and explicit operation-to-adapter registry; report file/line and evidence. Support literal dictionary accesses only for initial automated repairs; dynamic accesses are unknown, not safe.
- R4: Generate candidate edits to a narrowly scoped synthetic consumer adapter. Deterministic baseline uses explicit fixture migration hints and checked AST transformations. Optional LLM provider returns structured candidate edits (not commands); same policy gates apply. If no model is available, baseline must remain fully functional; do not claim LLM-backed results without running it.
- R5: Validate each candidate using immutable contract and regression tests against provider v2. Preserve normalized consumer output; test failure must not modify live files. Maximum two attempts per incident; stop on unsupported changes or invalid candidates.
- R6: Present diff, test evidence, candidate hash and explicit approve/reject action; apply only the exact approved candidate if source and target contract hashes still match. Store original bytes for rollback; refuse rollback if later modifications conflict.
- R7: Persist incident state, evidence, patch hashes, approvals, attempts, errors and rollback events in SQLite; expose a local dashboard and API. No real payment data or transactions.
- R8: Provide reproducible labeled benchmark covering supported, compatible, ambiguous and unsupported cases, including adversarial inputs. Compare deterministic baseline with optional LLM on same fixtures where actually available.

## Demo
Provider v1 returns {"transaction_id":"demo-001","amount":100}; v2 returns {"payment_id":"demo-001","amount":100}. Consumer still returns canonical transaction_id. A trusted migration hint permits mapping payment_id to that canonical field. Show original failure, proposed patch, passing tests, approval, applied result and rollback. Rollback restores original source and may reintroduce incompatibility with v2; demonstrate against v1 as well.

## Quality and boundaries
Python 3.11 or 3.12, FastAPI, Pydantic, SQLite, pytest, Ruff; server-rendered HTML or small vanilla JS dashboard, no separate frontend build. Localhost only, no real credentials, no mandatory cloud or paid API. Docker-based isolated validation is required for executing generated code; if Docker unavailable, stop before generated-code execution and report blocker. Use synthetic authorized fixtures only. Limit input size (1 MiB), candidate edits (one allowlisted adapter, max 50 changed lines), validation time (60 seconds) and captured output (64 KiB). Single operator, one active mutation per workspace. No general-purpose code repair, arbitrary repository ingestion, live API monitoring, distributed deployment or arbitrary shell execution in MVP. Optional extensions: additional schema constructs, model providers, monitoring. Machine capabilities and installed tools unverified; record actual environment before choosing versions.
