# AUDIT_SECURITY_INVARIANTS (this variant)

Status legend: HOLDS (demonstrated in executed layers) · HOLDS* (demonstrated, but real-network confirmation NOT VERIFIED) · VIOLATED · N/A.

| ID | Invariant | Status | Principal evidence |
|---|---|---|---|
| V1 | Validators cannot approve materially contradictory results | HOLDS* | 80+ divergent leader/validator pairs; 8 real-executor validator scenarios; mutants 0–5, 9–16 killed |
| V2 | Every model-originated decision field is compared exactly (rule id, finding, reason code, evidence refs, completeness) | HOLDS* | `validator_fn` L836–850; tests; mutant "evidence refs not part of canonical findings" killed |
| V3 | Outcome, rank, state and result commitment are derived by the contract from the accepted findings, never taken from the model | HOLDS | `_derive_outcome` L458; completion-oracle property test (400 examples); A-07 |
| V4 | Unverified data is never presented as consensus-verified | HOLDS (with F-A1/F-A2 caveats) | field classification in AUDIT_TRACEABILITY_MATRIX §B; the agent record and version label are *registry/derived* values, not model output |
| V5 | A record cannot be confused with another record | HOLDS | counter ids, range-checked lookups, commitments bind case id; 349 security tests, model-based sequences |
| V6 | Unauthorized callers cannot perform privileged operations; authority = immediate caller | HOLDS | role matrix (49 tests), real executor sender/origin, mutants #29,#51,#59,#62,#73 killed |
| V7 | The source evaluated is the committed source | HOLDS | A-06 rebuilds the decision commitment from the prompt contents; 34 bundle-tamper cases reject before any LLM call |
| V8 | Invalid/incomplete execution cannot become a final state | HOLDS* | 10 failure classes ×3 retries; provider 5xx/429/empty/garbage in the real executor; F-02 re-check; mutants #50,#60,#63 killed |
| V9 | A temporary failure is never read as a negative finding | HOLDS | provider failure ⇒ `INTERNAL_ERROR`/`LLM_UNUSABLE`, case unchanged; mutant "provider failure becomes default NOT_ESTABLISHED" killed |
| V10 | Hostile inputs stay bounded | HOLDS | 300 KB inputs rejected by `len()` first; depth/size boundaries; real-executor timings; no regex/HTML parsing exists |
| V11 | Track record counters change only by an accepted resolution (+1 on record) and never twice for one case | HOLDS | A-09, `test_track_record_counts_each_accepted_outcome_exactly_once`, mutants 66–72 killed |
| V12 | The track record is a trustworthy measure of an agent's quality | **VIOLATED** | A-01 (xfail): self-dealing inflates `upheld`; `decisions` includes unreviewed decisions (F-A1) |
| V13 | The agent version recorded for a decision is the version registered when it was taken and cannot be rewritten | HOLDS | `test_old_decision_still_resolves_after_the_agent_is_upgraded`, mutants 64,65,70,75 killed |
| V14 | The agent version label is authenticated | N/A / not provided | owner-assigned string (F-A2) |
| V15 | Numeric tolerance cannot cross a decision threshold | N/A (no scores/tolerances) — severity vs cap boundary tested exhaustively (16 pairs) | A-08; source guard test |
| V16 | Duplicate/dependent evidence is not counted as independent corroboration | HOLDS | duplicate content rejected within a manifest, shown-not-citable across manifests; no external retrieval exists |
