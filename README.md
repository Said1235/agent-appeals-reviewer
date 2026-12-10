# Agent Appeals Reviewer

A GenLayer Intelligent Contract (GenVM v0.4) that lets people **appeal decisions made by automated agents** — a denied request, a flagged account, a blocked action — and have them re-judged, rule by rule, by independent AI validators.

> **Provenance:** adapted from ModerationAppeals, a previously audited contract. The adaptation changes the domain vocabulary and adds the two features listed below; **that audit does not cover this variant.**

## The idea in one minute
1. The operator deploys the contract (no constructor arguments) and publishes a **charter** — a versioned list of rules, each with a maximum decision severity.
2. The operator registers each automated agent with a **version label** (for example `triage-bot-2.1`).
3. A registered agent records a **decision** about a person: severity 1–4, the rules it relied on, the content it judged, its rationale and its evidence. Only fingerprints (SHA-256 commitments) are stored.
4. The affected person can **appeal** within a window (default 7 days, minimum 24 h).
5. Anyone may then trigger the **review**. The caller supplies the original material again; the contract recomputes every fingerprint *before* any AI is consulted. A leader proposes findings per rule; each validator re-runs the review itself and the result is accepted only if **every** field matches.
6. The contract — not the AI — derives the outcome from the findings: `DECISION_UPHELD`, `DECISION_REVERSED`, `DECISION_MODIFIED` (with the highest severity the established findings support) or `INDETERMINATE`.

If the AI fails, validators disagree or the material does not match, nothing is stored and the appeal stays open for a retry. A decision nobody appeals is simply closed — silence is never treated as approval.

## What this variant adds
| Feature | Behaviour |
|---|---|
| **Agent version binding** | `register_agent(address, version)` stores a version label. Each decision records the version that took it; the label is part of the decision's commitment and is shown to the reviewing validators. Upgrading an agent never rewrites past decisions, which still resolve under their original version. |
| **Agent track record** | `get_agent_record(address)` returns decisions taken and accepted appeal outcomes (upheld / reversed / modified / indeterminate). Only an accepted resolution changes the counters; failures and unappealed closures do not. The record survives deregistration and re-registration. |

## Interface
| Method | Caller | Purpose |
|---|---|---|
| `publish_policy(policy_json) -> version` | owner | new charter version (immutable once published) |
| `set_appeal_window(seconds)` | owner | window for **new** decisions (86 400 – 31 536 000 s) |
| `register_agent(address, version)` / `deregister_agent(address)` | owner | manage reviewed agents |
| `transfer_ownership(new_owner)` / `accept_ownership()` | owner / pending owner | two-step handover |
| `record_agent_decision(subject, severity, policy_json, rule_ids, content, context, reason_code, rationale, evidence_json) -> case_id` | registered agent | log a decision |
| `submit_appeal(case_id, appeal_statement, appeal_evidence_json)` | the affected address | open the appeal |
| `resolve_appeal(case_id, policy_json, content, context, rationale, agent_evidence_json, appeal_statement, appeal_evidence_json)` | anyone | run the review |
| `close_unappealed_case(case_id)` | anyone | close after the window, no verdict |
| views | anyone | `get_case`, `get_agent_record`, `is_agent`, `get_current_policy_metadata`, `get_policy_hash`, `get_configuration`, `get_limits` |

States: `DECISION_RECORDED → APPEAL_SUBMITTED → {DECISION_UPHELD | DECISION_REVERSED | DECISION_MODIFIED | APPEAL_INDETERMINATE}`, or `DECISION_RECORDED → UNAPPEALED_CLOSED`.
Severities: 1 Notice · 2 Restriction · 3 Suspension · 4 Termination.

## Things to know
- Calldata and results are public; fingerprints keep raw text out of contract *state*, not out of the chain.
- Submitted evidence is never authenticated; wallets are the only identity.
- Requiring every finding to match exactly favours rigour over liveness: with real models a review may need a retry.
- Verified locally only (see below). **Not tested on Studio or with real validators/models.**

## Verification status (this variant)
| Check | Result |
|---|---|
| `genvm-lint check` / `typecheck --strict` | valid, 17 methods / 0 errors (lint warnings E010, E014 are known false positives of linter 0.11.1rc2) |
| `pytest tests/direct tests/security` | 590 passed (Direct Mode, mocked LLM; includes the real validator callback, property-based tests and 120 model-based sequences) |
| Real GenVM executor rc14, scripted LLM provider | schema loads; `tools/real_engine/agent_check.py` 15/15 |
| Studio / real consensus / mutation testing of this variant | **not run** |

## Run it
```bash
python3 -m venv venv && . venv/bin/activate && pip install -r requirements.txt
export GENVM_VERSION=v0.6.0-rc14
genvm-lint check contracts/agent_appeals_reviewer.py --json
pytest tests/direct tests/security -q
```
Deploying needs the `genlayer` CLI ≥ 0.40.0 and fee estimation for every write; check the runner hash in the contract header against your target network first.
