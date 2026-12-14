# Release checklist
All items require evidence from actual repository, not chat claims.
- [ ] R1–R8 implemented, limitations documented; unsupported schema features explicitly reported.
- [ ] Clean installation on documented supported environment with locked dependencies; local demo runs without paid services.
- [ ] End-to-end real fixture workflow verified, including pre-repair failure, detection, impact, candidate, isolated tests, explicit approval, apply, successful integration and rollback.
- [ ] Tests cover malformed/unknown inputs, ambiguous rename, incompatible candidates, test failure, timeouts, missing isolation, stale approvals, traversal/symlinks, malicious model output, concurrent and interrupted mutation, rollback conflict, dashboard injection and CSRF.
- [ ] Full test and lint commands executed; CI result accurately described. Generated-code validation uses real restricted container, not mock-only evidence.
- [ ] Benchmark reproducible with raw results, labeled fixtures, denominators, environment and baseline comparison; zero observed unauthorized mutations required, not a proof of universal safety. Optional LLM results labeled separately; absent model clearly disclosed.
- [ ] README includes setup, commands, architecture, API, demo, test/benchmark method, tradeoffs and limitations. Actual screenshots or recorded demo prepared.
- [ ] RELEASE_REPORT.md lists verified features, commands, results, known defects and risks; independent owner demo completed.
- [ ] Secrets, private data, licenses and dependency vulnerabilities reviewed; unresolved serious issues block publication. No production readiness or deployment claims without evidence.
- [ ] GitHub publishing and resume bullets approved by owner; attribution and measured outcomes truthful. Learning phase uses actual source, tests and decisions.
