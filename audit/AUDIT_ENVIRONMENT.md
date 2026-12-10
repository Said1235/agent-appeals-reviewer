# AUDIT_ENVIRONMENT

| Item | Value (recorded 2026-12-09 UTC) |
|---|---|
| Audited source | `contracts/agent_appeals_reviewer.py`, 987 lines, sha256 `42c4d0f3ec32480f85b929b3c7304b3fffe4ffc2c3fb8d10263b123edb2a0d29`, Git baseline `054356e` |
| Production changed during the audit | **No** — sha256 re-verified after every execution phase (`evidence/00_production_sha256_baseline.txt`) |
| Python | 3.12.3 |
| GenLayer SDK (Direct Mode) | genlayer-test 0.30.0, genlayer-py 0.19.0 (SDK source from the extracted runner bundle) |
| Runner pinned in the header | `py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0` |
| GenVM executor used for real-runtime tests | `v0.6.0-rc14` (local, `GENVM_VERSION`); fake OpenAI-compatible LLM provider |
| Linter / type checker | genvm-linter 0.11.1rc2 (`check`, `typecheck --strict`) |
| Other tools | cloudpickle 3.1.3, pytest 9.2.0, hypothesis 6.170.27, pycryptodome 3.24.1 |
| Host | 1 CPU, 3 GB RAM, Linux sandbox, no access to Studio/Studio Next/Bradbury, GenLayer CLI not installed |
| Protocol / consensus version | Not observable here (no live network). Studio v0.123 / GenVM v0.4 per project announcements — **UNVERIFIED** |

## Commands used
```
genvm-lint check contracts/agent_appeals_reviewer.py --json
genvm-lint typecheck contracts/agent_appeals_reviewer.py --strict
pytest tests/direct tests/security tests/audit -q -p no:cacheprovider
MUT_STAGES='tests/direct;tests/security;tests/audit' MUT_RANGE='a:b' python tools/mutation_runner.py contracts/agent_appeals_reviewer.py tools/mutants_agent.py
tools/real_engine/{services.py up --llm, dump_schema.py, agent_check.py, audit_check.py}
```
## Compatibility notes
- Official docs fetched (previous engagement phase, 2026-12-02): equivalence principle, error handling, prompt injection, transaction context. They use v0.2 vocabulary (`run_nondet_unsafe`, `gl.message_raw`); the installed SDK uses `run_nondet_default` (sandboxed) and `gl.message.*`. The contract follows the **installed** API. Pages listed in this audit's brief that were **not** re-fetched now: testing, consensus-v06-migration, sdk.genlayer.com index — treated as UNVERIFIED sources.
- Direct Mode limits (all recorded as test-environment limitations): no storage rollback after `UserError`; cannot re-address a deployed contract; cannot interleave transactions; LLM is a scripted mock.
- genvm-linter 0.11.1rc2 reports E010 (L483) and E014 (L111, L124) — known false positives (it only knows v0.2 names); the real executor loads and runs the same code.
