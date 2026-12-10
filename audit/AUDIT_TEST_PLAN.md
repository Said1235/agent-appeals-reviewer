# AUDIT_TEST_PLAN — adversarial matrix for Agent Appeals Reviewer

Execution layers: **D** = Direct Mode (genlayer-test 0.30.0, mocked LLM, `check_pickling=True`) · **R** = real GenVM executor rc14 with scripted fake provider · **S** = Studio/real consensus (NOT AVAILABLE) · **M** = mutation.
Expected result = the *secure* behaviour; PASS only when the contract showed it.

| ID | Category | Function(s) | Scenario | Expected | Layer / test location |
|---|---|---|---|---|---|
| T01 | Normal execution | all | valid deploy→register→publish→decide→appeal→resolve→close | succeeds, exact ids | D tests/direct/test_cases, test_resolution; R agent_check |
| T02 | Invalid inputs | all writes | oversize, malformed JSON, bool/float ints, lone surrogate, deep nesting, NaN, duplicate keys | controlled `[EXPECTED]` error, no state change | D test_config, test_resource_exhaustion, test_properties; R audit_check hostile |
| T03 | Leader/validator agreement | `validator_fn` | identical independent findings | agree | D test_consensus*; R |
| T04 | Disagreement | `validator_fn` | different finding / reason / refs / missing / extra / duplicate / unknown rule | disagree | D test_consensus_adversarial (≈40); R 6 scenarios |
| T05 | Partial agreement | `validator_fn` | same overall outcome, different rule findings | disagree | D `test_any_criterion_difference_is_disagreement` |
| T06 | Missing fields | result schema | missing keys, empty findings, null | rejected | D, fuzz (20 000 random leader results) |
| T07 | Extra fields | result schema | `verdict`, `case_id`, `confidence`, … | rejected | D |
| T08 | Numerical boundaries | `_derive_outcome`, window | severity vs cap (16 pairs), window ±1 s, size bounds | exact | D A-08, test_config |
| T09 | Source integrity | `resolve_appeal` | tampered content/context/rationale/evidence/policy/appeal | rejected before any LLM call | D test_recovery_bundle (23) + test_resolution (11); A-06 |
| T10 | Record identity | `_get_case`, counters | 0/-1/2^70/unknown ids, same wallet many cases, replay | exact record, `CASE_NOT_FOUND` | D test_state_machine, model-based (120 seq.) |
| T11 | Concurrency | `resolve_appeal` | stale result after another resolution (simulated), duplicate calls | stale attempt reverts; no double count | D F02 test, A-09 |
| T12 | Authorization | all writes | role matrix, sender vs origin, zero address, pending owner | rejected | D test_access_control; R sender/origin |
| T13 | State transitions | all | 7 states × 3 operations; invalid/terminal | rejected, state unchanged | D test_state_machine (transition table) |
| T14 | LLM failures | `_assess` | empty, prose, invalid JSON, wrong schema, provider failure (D: exception, R: HTTP 500/429) | no verdict, no write | D test_failure_and_finalization; R |
| T15 | Prompt injection | `_build_prompt` | 12 payload families × every user channel | instruction head byte-identical; data in one JSON line | D test_prompt_injection |
| T16 | External retrieval | — | — | NOT APPLICABLE (no web access) | source guard |
| T17 | Resource exhaustion | validators | 300 KB inputs, depth, quote storms, worst-case prompt | bounded rejection / evaluable (42.6 KB prompt) | D, R timings |
| T18 | Storage integrity | resolve | persisted findings == consensus result; commitment recomputed | equal | D A-07 |
| T19 | Retry behaviour | resolve | failure ×3 then success; duplicate success | no corruption; one verdict | D, R |
| T20 | Transaction lifecycle | — | accepted vs executed successfully | needs live network | S — **NOT RUN** |
| T21 | New: agent registry | `register_agent`, `deregister_agent`, `_is_agent` | owner-only, label validation, re-registration, deregistered agent | as specified | D tests/direct/test_agent_features, A-02..A-05 |
| T22 | New: version binding | decision commitment, prompt | upgrade after decision; version in prompt | history immutable | D, mutants 64,65,70,75 |
| T23 | New: track record | `resolve_appeal`, `get_agent_record` | exactly-once counting, failure/close do not count, deregistered agents | correct | D, A-09; mutants 66–72 |
| T24 | New: track-record manipulation | registry/stats | self-dealing farm | should not be inflatable | D A-01 → **FAIL (F-A1)** |
| T25 | Strict mocks | key flows | unused/missing mock | none | D A-10 |
| T26 | Test sensitivity | whole contract | 76 single-point mutants | all killed except equivalents | M |
