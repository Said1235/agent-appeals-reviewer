"""Pure helpers for the direct tests. NOTHING here imports genlayer at module level (the SDK is only importable
after the direct plugin has deployed a contract). Commitments are recomputed with an INDEPENDENT implementation."""
import hashlib
import json

PROMPT_RE = r"AGENT-APPEAL-ADJUDICATION"

RULES = [
    {"id": "SPAM", "description": "No repetitive unsolicited promotion.", "violation_criteria": "Repeated or clearly unsolicited promotional behaviour.", "max_severity": 2},
    {"id": "HARASSMENT", "description": "No targeted abuse.", "violation_criteria": "Distinguish targeted abuse from quotation, criticism or reporting.", "max_severity": 3},
    {"id": "THREATS", "description": "No threats of violence.", "violation_criteria": "A credible threat directed at a person.", "max_severity": 4},
]


def policy(rules=None, name="Test Community Policy", **extra):
    doc = {"schema_version": 1, "name": name, "rules": rules if rules is not None else RULES}
    doc.update(extra)
    return doc


def pj(doc) -> str:
    return json.dumps(doc)


def ev(*items) -> str:
    return json.dumps({"items": [{"id": i, "description": d, "content": c} for (i, d, c) in items]})


NO_EV = ev()


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def commit(domain: str, parts) -> str:
    h = hashlib.sha256()
    for p in [domain] + list(parts):
        b = p.encode("utf-8")
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)
    return h.hexdigest()


def canon_policy_hash(doc) -> str:
    d = {"schema_version": doc["schema_version"], "name": doc["name"], "rules": sorted(doc["rules"], key=lambda r: r["id"])}
    return commit("AR1/policy", [canon(d)])


def canon_evidence(items) -> str:
    return canon({"items": sorted(({"id": i, "description": d, "content": c} for (i, d, c) in items), key=lambda x: x["id"])})


def finding(rule_id, finding_value, code, refs=()):
    return {"rule_id": rule_id, "finding": finding_value, "reason_code": code, "evidence_refs": list(refs)}


EST = ("VIOLATION_ESTABLISHED", "DIRECT_TEXT_MATCH")
NOT = ("VIOLATION_NOT_ESTABLISHED", "NO_POLICY_MATCH")
IND = ("INDETERMINATE", "INSUFFICIENT_CONTEXT")


def reply(findings) -> str:
    return json.dumps({"findings": findings})


def reply_for(spec: dict, refs=None) -> str:
    """spec: {"RULE": EST|NOT|IND}"""
    refs = refs or {}
    return reply([finding(r, v[0], v[1], refs.get(r, ())) for r, v in spec.items()])


import itertools
EST_, NOT_, IND_ = 'VIOLATION_ESTABLISHED', 'VIOLATION_NOT_ESTABLISHED', 'INDETERMINATE'


def oracle(findings: dict, rank: int, caps: dict):
    """INDEPENDENT specification of the decision: resolve every INDETERMINATE rule both ways ("completions"); the verdict is definite
    only if every completion yields the same (outcome, rank); otherwise INDETERMINATE.  No matrix, no precedence list is copied."""
    unknown = [r for r, f in findings.items() if f == IND_]
    seen = set()
    for bits in itertools.product([False, True], repeat=len(unknown)):
        est = {r for r, f in findings.items() if f == EST_} | {r for r, b in zip(unknown, bits) if b}
        if not est:
            seen.add(("DECISION_REVERSED", 0))
        else:
            permitted = max(caps[r] for r in est)
            seen.add(("DECISION_UPHELD", rank) if rank <= permitted else ("DECISION_MODIFIED", permitted))
    return seen.pop() if len(seen) == 1 else ("INDETERMINATE", 0)


