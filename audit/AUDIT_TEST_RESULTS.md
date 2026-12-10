# AUDIT_TEST_RESULTS (actual executions, 2026-12-09)

## Executions
| Layer | Command | Result |
|---|---|---|
| Static | `genvm-lint check … --json` | ok, 17 methods (10 write, 7 view), ctor 0 params; warnings E010 L483, E014 L111/L124 (known false positives) |
| Static | `genvm-lint typecheck … --strict` | 0 errors, 0 warnings |
| D | `pytest tests/direct tests/security tests/audit` | **621 passed, 1 xfailed** (direct 241, security 349, audit 32 collected) — `evidence/04_final_pytest.txt` |
| R | `tools/real_engine/dump_schema.py` | deploy RETURN, get-schema RETURN, 17 methods |
| R | `tools/real_engine/agent_check.py` | **15/15** — `evidence/05_real_engine_agent_check.txt` |
| R | `tools/real_engine/audit_check.py` | **24/24** (provider HTTP 500/429/empty/garbage, validator vs good/failed leader, sender≠origin, deadline ±1 s, closure, two real instances, 320 KB input, lone surrogate, 5000-digit int, deep nesting) — `evidence/06_real_engine_audit_check.txt` |
| M | `mutation_runner.py` (3 stages) on 76 mutants | **73 killed, 3 survived** — `evidence/03_mutation_run.txt` |
| S | Studio / real validators / real models | **NOT RUN** (no network, no CLI) |

## Matrix outcome
| ID | Result | Note |
|---|---|---|
| T01–T03, T05–T15, T17–T19 | PASS | evidence in the layers above |
| T04 | PASS | D (≈40 divergent pairs) and R (6 validator scenarios) |
| T16 | NOT APPLICABLE | no external retrieval in the contract |
| T20 | **NOT RUN** | requires live network |
| T21–T23, T25, T26 | PASS | |
| T24 | **FAIL — F-A1** | secure expectation (record not inflatable) is false; kept as `xfail strict` |
| Real-model prompt-injection resistance | **NOT RUN** | tests are structural only |
| Real multi-validator rotation / undetermined transaction | **NOT RUN** | |

## Mutation survivors (equivalent)
- #3 *validator never compares status*: a status mismatch leads the next comparison (`findings` vs failure code) to return `False` anyway.
- #5 *validator unconditionally True at the last line*: reached only with identical canonical findings, from which the derived outcome is identical.
- #56 *agent may appeal own decision*: `record_agent_decision` forbids `subject == agent`, so the second disjunct cannot be reached.
Killed mutants of note: state written before consensus (#50, #63), re-check removed (#60), provider failure → default verdict (#48), validator exception = agreement (#47), origin instead of sender (#51, #62), version not bound (#64, #75), version hidden from validators (#65), counters wrong/reset (#66–#72), registry not owner-only (#73), label unvalidated (#74).

## Limitations of these results
Direct Mode: no rollback, no interleaving, mocked model; real executor: scripted provider; the two together do not prove behaviour with real validators. A mutation score applies to the listed mutants only.
