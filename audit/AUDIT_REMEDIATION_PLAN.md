# AUDIT_REMEDIATION_PLAN (not implemented — authorization required)

| Priority | Finding | Required correction | Affected components | Regression risk | Regression tests | Authorization needed |
|---|---|---|---|---|---|---|
| 1 | F-A1 | Treat `get_agent_record` as statistics: add a derived `reviewed` field and document that counters are not a reputation signal (or remove outcome counters if no consumer needs them) | `AgentRecord`, `get_agent_record`, README | Low: new view field only; removing counters would be a breaking change | extend `test_agent_features.py`; flip `test_A01` to a documentation test | **Yes** (public view schema) |
| 2 | Verification gap | Run `tests/integration` on a fee-charging Studio with several real validators (deploy, register, decide, appeal, resolve, forced disagreement) and the simultaneous-resolution experiment | test scripts only | none | integration suite | No (no production change) |
| 3 | F-A2 | Document the label as non-attested; optionally keep a version history list per agent | `register_agent`, storage | Medium if storage added | version-history tests | **Yes** if storage changes |
| 4 | F-04 (inherited) | Operational policy for stuck appeals (monitoring, re-record under new evidence); a governed "withdraw decision" is new functionality | process / future version | — | — | **Yes** |
| 5 | Mutation survivors | none required (3 equivalent survivors analysed in AUDIT_TEST_RESULTS) | — | — | — | No |
| 6 | Documentation | state in the README that the base audit does not cover this variant (already stated) | README | none | — | No |
