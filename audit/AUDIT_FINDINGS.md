# AUDIT_FINDINGS

Scope: `contracts/agent_appeals_reviewer.py` (sha256 `42c4d0f3…2d29`). The base logic was derived from an already-audited contract (ModerationAppeals v1.1); this audit **re-verified the whole variant** and concentrated on its new code (agent registry L644–665, version binding L367–400/L682–757, track record L111–122/L866–884, `get_agent_record` L926). No production file was modified. Evidence classes: CONFIRMED · POTENTIAL · INFORMATIONAL · NOT VERIFIED.

**No CRITICAL or HIGH finding.** One LOW (conditionally MEDIUM) confirmed weakness; the rest are informational.

## F-A1 — Per-agent track record is not manipulation-resistant and is selection-biased — LOW (MEDIUM if consumed as reputation) — CONFIRMED weakness
- **File / location:** `record_agent_decision` L682–757 (`decisions` +1, L≈756), `resolve_appeal` L866–884 (`upheld/reversed/modified/indeterminate`), `get_agent_record` L926.
- **Root cause:** the counters are driven by actions that a registered agent (or its operator) controls: it chooses who the subject is, and a subject controlled by the same party can appeal with a weak statement so that the review upholds the decision. `decisions` also counts every decision, reviewed or not.
- **Scenario / evidence:** `tests/audit/test_audit_new_surface.py::test_A01_track_record_cannot_be_farmed_by_self_dealing` (`xfail strict`): 5 decisions against 5 sock-puppet subjects, each appealed and upheld ⇒ `upheld == 5`. `test_A01b_…`: 5 decisions, 1 reviewed ⇒ ratios mislead.
- **Expected:** a record used to judge an agent should not be raisable by the agent. **Actual:** it can be raised at gas cost only.
- **Impact:** only matters if an integration or a person treats `get_agent_record` as reputation. It does not affect any verdict, state transition, authorization or fund.
- **Recommendation:** document the field as *activity statistics, not reputation*; or expose `reviewed = upheld+reversed+modified+indeterminate` next to `decisions`; or weight/validate by subject diversity off-chain. Changes the public view schema only if fields are added; **needs authorization before any change**.
- **Status:** unresolved by design (audit is read-only).

## F-A2 — The agent version label is an unauthenticated owner claim — INFORMATIONAL — CONFIRMED
- **Location:** `register_agent` L644; `_is_version_label` L≈166.
- **Fact:** the label is validated for shape only; two agents can share a label, a label can be reused for different code, the contract keeps no per-agent version history (only the current label and, per case, the label at decision time). `test_A04_…`.
- **Impact:** the version binding proves *which label the owner had registered*, not which software ran. Do not describe it as attestation.

## F-A3 — No time-limited or bounded growth of registry / cases — INFORMATIONAL — HIGH-CONFIDENCE
Agents are registered by the owner only; each agent can create unlimited cases (storage grows with use). Inherited, unchanged from the base design.

## Inherited items re-examined (code unchanged; re-tested on this variant)
| ID (base audit) | Summary | Status here |
|---|---|---|
| F-02 post-consensus state re-check | present (L854); F-02 reproducer, A-09, mutant #60/#63 killed | HOLDS in Direct Mode; real-network interleaving **NOT VERIFIED** |
| F-01 instance-bound commitments | present (`contract_hex`); real executor: two instances → different commitments | HOLDS (real executor) |
| F-03 appeal-window floor 24 h | present (L23) | HOLDS (owner still controls window within [24 h, 365 d]) |
| F-04 adversarial text can make an appeal unresolvable (liveness) | POTENTIAL, MEDIUM; unchanged; demonstrated only with a simulated model | OPEN by design (no timeouts/forced verdicts) |
| F-05 strict equality of evidence refs lowers liveness | INFORMATIONAL | by design |
| F-06 agreement on identical LLM failures vs official advice to disagree | INFORMATIONAL | by design |
| F-10 transaction-timestamp trust | NOT VERIFIED | open |

## Test-environment limitations (not contract defects)
Direct Mode keeps writes made before a revert (no rollback); it cannot interleave transactions or re-address a contract; the LLM is scripted. No Studio or real-validator run was possible.

## Disagreements between first and second review
None on severity. The second pass (attacker view: farm the counters, impersonate via `origin`, replay decisions, hide an agent upgrade, resolve a stale case) produced F-A1 and F-A2 and confirmed the others protected.
