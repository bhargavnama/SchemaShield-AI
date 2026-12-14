# Release provenance

This privacy-sanitized source snapshot uses the independently accepted SchemaShield implementation. The original development history and operational evidence are retained in the private repository. The public Git history starts with the snapshot.

| Source reference | Private revision |
| --- | --- |
| Independently accepted implementation | `13d8e021faad964b24fd1c44659502d48afc4d43` |
| Technically accepted release candidate | `5fef79afaea9f894b94bf64f9e2c8a48af6630ea` |
| Documentation revision used for the export | `8c49e32008409c40f17b5639b762ec1aac42a80e` |

The export compared every tracked file's bytes and Git mode against the documentation revision. All product source, tests, the original adapter, the five design blueprints, benchmark corpus, labels, frozen expectations, historical captures, build inputs, dependency lock, and CI workflow and provisioning scripts are byte-identical. Only the documents below differ.

| Document | Publication-specific change |
| --- | --- |
| `README.md` | Links to the public evidence summary and identifies historical test scope. |
| `RELEASE_REPORT.md` | Replaces private CI references and directs readers to current setup for snapshot reproduction. |
| `PROGRESS.md` | Removes private run identifiers and local evidence paths. |
| `DECISIONS.md` | Removes the private repository identifier from the historical transfer decision. |
| `docs/release/H5_RELEASE_READINESS.md` | Preserves accepted results and advisory context while removing private links, run and artifact IDs, and workstation evidence locations. |
| `docs/security/H2_DIAGNOSTIC_WORKFLOW_CORRECTNESS.md`, `docs/security/H3_AI_PROVENANCE_BENCHMARK_INTEGRITY.md`, `docs/security/H4_SCOPED_SECURITY_HARDENING.md` | Removes temporary verification paths and identifies checks that require the original history or private review records. |
| `RELEASE_PROVENANCE.md` | Maps this snapshot to the private revisions and records the verification scope. |

The primary and holdout validation bundle identities were recomputed from the snapshot and matched the accepted release.

| Validation context | Bundle SHA-256 |
| --- | --- |
| Primary | `bb9f143315ed470ee7529150dcffac2f60d07aa1157973aa98d4b0ccb99290ca` |
| Holdout | `53e43ee661ca0cafff4ed4f8c4de23d902e985d3a9df80d674753cb94665dc7f` |

Historical verification of the private candidate passed 480 default checks and ten separate Docker and Chromium opt-ins on each evaluated environment, macOS ARM64 and Ubuntu 24.04 AMD64. The private hosted job ran once successfully for the accepted candidate. H5.5 independently checked the five-file artifact and both 28-case synthetic benchmark reports. The artifact's SHA-256 is `e419493bb8d8551b243e3e50d463f9a8ae55cecd142ae5ea10188b2c83d6130c`. That checksum identifies the retained private evidence. The public snapshot has its own commit identity and has yet to run in hosted CI. The full test suites were not repeated for this byte-equivalent export.

Genuine Ollama verification is historical H4.1 evidence for two bounded repairs. The evaluated workflow uses synthetic fixtures and a trusted local host and Docker daemon. Reproduction uses a locked editable installation from the source checkout. [Reproduction and limitations](README.md#setup) · [Verification details](docs/release/H5_RELEASE_READINESS.md#h543-hosted-validation-and-h55-acceptance)
