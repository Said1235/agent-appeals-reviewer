# AUDIT_TRACEABILITY_MATRIX

## A. Invariant → code → validator check → tests → result → findings
| Invariant | Contract location (file `agent_appeals_reviewer.py`) | Validator / consensus check | Tests | Result | Findings |
|---|---|---|---|---|---|
| V1 contradictory results rejected | `validator_fn` L836–850, `_check_result` L440, `_normalize_findings` L407 | status, findings, derived outcome compared; leader shape re-validated; non-`Return` ⇒ `False` | tests/direct/test_consensus.py, security/test_consensus_adversarial.py, R scenarios | HOLDS* | – |
| V2 every model field compared | `_normalize_findings` (canonical sort of refs/findings only) | `theirs[1] != mine[1]` | mutants 0, 13, 15, 53 killed | HOLDS* | – |
| V3 outcome derived | `_derive_outcome` L458; post-consensus block L853–884 | `_derive_outcome(theirs) == _derive_outcome(mine)` (redundant by design) | test_properties oracle; A-07, A-08 | HOLDS | – |
| V4 unverified ≠ verified | `get_case` L898, `get_agent_record` L926 | n/a | field table §B | HOLDS with caveat | F-A1, F-A2 |
| V5 record identity | `_get_case` L617, counter in `record_agent_decision` | – | test_state_machine, test_stateful_sequences (120) | HOLDS | – |
| V6 authorization | `_only_owner` L613, `_is_agent` L609, checks in L682/L758/L667–680 | – | test_access_control, R sender/origin; mutants 29,51,59,62,73 | HOLDS | – |
| V7 source == committed | `_decision_commitment` L367, `resolve_appeal` L778–832 | commitment recomputed before the LLM | test_recovery_bundle, A-06 | HOLDS | – |
| V8 no final state on failure | writes only after L851; recheck L854 | consensus on failure ⇒ `UserError`, no write | test_failure_and_finalization, R provider failures; mutants 50,60,63 | HOLDS* | – |
| V9 failure ≠ negative finding | `_assess` L480 | FAILED vs OK ⇒ disagree | mutant 48 | HOLDS | – |
| V10 bounded inputs | `_check_text`, `_depth_ok`, `_validate_*` L279–365 | – | test_resource_exhaustion, R hostile | HOLDS | – |
| V11 counters exact | L866–884 (+ record increment) | – | test_agent_features, A-09; mutants 66–72 | HOLDS | – |
| V12 record trustworthy | same | – | A-01 | **VIOLATED** | **F-A1** |
| V13 version immutable per decision | `Case.agent_version` L124+, commitment L367 | commitment recomputed from stored version | test_agent_features; mutants 64,65,70,75 | HOLDS | – |
| V16 evidence independence | `_validate_evidence` L319, `_build_prompt` L502 | refs restricted to `allowed_refs` | test_adversarial; mutants 33,34,54 | HOLDS | – |

## B. Exposure classification of every value a caller can read
| Field / view | Source | Consensus-verified? |
|---|---|---|
| `findings` | model, strictly validated, accepted by consensus | **Yes** |
| `outcome`, `final_rank`, `state`, `result_commitment`, `resolved_at`, `resolver` | derived deterministically from accepted findings / tx context | derived from verified data |
| `decision_commitment`, `appeal_commitment`, `policy_hash`, `rule_ids`, `severity`, `reason_code`, `subject`, `agent`, `created_at`, `appeal_deadline` | caller input validated and hashed | not model-verified (commitments of caller data) |
| `agent_version` | owner registry label | **No** (F-A2) |
| `get_agent_record.*` | counters driven by accepted outcomes and agent activity | derived, but manipulable (F-A1) |
| `get_configuration`, `get_limits`, policy metadata | owner configuration / constants | n/a |

## C. Tests → layers
Direct 241 · security 349 · audit 32 (31 pass + 1 expected failure) · real executor 15 + 24 · mutation 76 (73 killed) · Studio 0.
