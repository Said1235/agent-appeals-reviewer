"""Phase 6.3: the recovery bundle is untrusted input."""
import json

import pytest
import helpers as H


def pending(world, **rec):
    cid = world.record(**rec)
    world.appeal(cid)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    return cid


@pytest.mark.parametrize("label,mutate,code", [
    ("evidence: duplicate json key", dict(agent_evidence_json='{"items":[],"items":[]}'), "BAD_EVIDENCE_JSON"),
    ("evidence: NaN", dict(agent_evidence_json='{"items":NaN}'), "BAD_EVIDENCE_JSON"),
    ("evidence: extra field", dict(agent_evidence_json='{"items":[],"x":1}'), "BAD_EVIDENCE_SCHEMA"),
    ("evidence: missing items", dict(agent_evidence_json="{}"), "BAD_EVIDENCE_SCHEMA"),
    ("evidence: list instead of object", dict(agent_evidence_json="[]"), "BAD_EVIDENCE_SCHEMA"),
    ("evidence: item missing id", dict(agent_evidence_json='{"items":[{"description":"d","content":"c"}]}'), "BAD_EVIDENCE_ITEM"),
    ("evidence: duplicate id appended", dict(agent_evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best price"), ("E1", "x", "y"))), "DUPLICATE_EVIDENCE_ID"),
    ("evidence: truncated content", dict(agent_evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best pric"))), "DECISION_COMMITMENT_MISMATCH"),
    ("evidence: extra item", dict(agent_evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best price"), ("E2", "x", "y"))), "DECISION_COMMITMENT_MISMATCH"),
    ("evidence: oversized", dict(agent_evidence_json="x" * 9000), "BAD_EVIDENCE_SIZE"),
    ("policy: malformed", dict(policy_json="{"), "BAD_POLICY_JSON"),
    ("policy: extra field", dict(policy_json=H.pj(H.policy(extra=1))), "BAD_POLICY_SCHEMA"),
    ("policy: wrong schema version", dict(policy_json=H.pj({**H.policy(), "schema_version": 2})), "BAD_POLICY_SCHEMA"),
    ("policy: rule renamed", dict(policy_json=H.pj(H.policy([{**H.RULES[0], "id": "SPAM2"}] + H.RULES[1:]))), "POLICY_HASH_MISMATCH"),
    ("policy: cap changed", dict(policy_json=H.pj(H.policy([{**H.RULES[0], "max_severity": 4}] + H.RULES[1:]))), "POLICY_HASH_MISMATCH"),
    ("policy: rule removed", dict(policy_json=H.pj(H.policy(H.RULES[:2]))), "POLICY_HASH_MISMATCH"),
    ("policy: empty string", dict(policy_json=""), "BAD_POLICY_SIZE"),
    ("content: empty", dict(content=""), "BAD_CONTENT"),
    ("content: normalization differs", dict(content="Buy my coins now!!! Buy my coins now!!!\u200b"), "DECISION_COMMITMENT_MISMATCH"),
    ("context: omitted (empty)", dict(context=""), "DECISION_COMMITMENT_MISMATCH"),
    ("appeal: statement empty", dict(appeal_statement=""), "BAD_STATEMENT"),
    ("appeal evidence: swapped with agent evidence", dict(appeal_evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best price"))), "APPEAL_COMMITMENT_MISMATCH"),
    ("appeal evidence: id renamed", dict(appeal_evidence_json=H.ev(("A2", "my reply", "I was joking."))), "APPEAL_COMMITMENT_MISMATCH"),
])
def test_malformed_or_substituted_bundles_are_rejected_without_mutation(world, direct_vm, label, mutate, code):
    cid = pending(world)
    before = world.case(cid)
    with direct_vm.expect_revert(code):
        world.resolve(cid, **mutate)
    assert world.case(cid) == before


def test_bundle_of_one_case_cannot_resolve_another_case_with_different_material(world, direct_vm):
    a = pending(world, content="Post A body")
    b = pending(world, content="Post B body")
    with direct_vm.expect_revert("DECISION_COMMITMENT_MISMATCH"):
        world.resolve(b, content="Post A body")
    with direct_vm.expect_revert("DECISION_COMMITMENT_MISMATCH"):
        world.resolve(a, content="Post B body")
    assert world.case(a)["state"] == world.case(b)["state"] == "APPEAL_SUBMITTED"


def test_old_bundle_still_resolves_after_a_policy_update(world):
    cid = pending(world)
    changed = [dict(r) for r in H.RULES]; changed[1]["description"] = "rewritten"
    with world.as_(world.owner):
        world.c.publish_policy(H.pj(H.policy(changed)))
    world.resolve(cid)                                                   # original policy document, case-bound version
    assert world.case(cid)["policy_version"] == 1 and world.case(cid)["state"] == "DECISION_UPHELD"


def test_the_current_policy_cannot_be_substituted_for_the_case_bound_one(world, direct_vm):
    cid = pending(world)
    changed = [dict(r) for r in H.RULES]; changed[1]["description"] = "rewritten"
    with world.as_(world.owner):
        world.c.publish_policy(H.pj(H.policy(changed)))
    with direct_vm.expect_revert("POLICY_HASH_MISMATCH"):
        world.resolve(cid, policy_json=H.pj(H.policy(changed)))


def test_self_reported_hashes_are_never_accepted_as_input(world):
    """The ABI has no hash parameter on resolve_appeal: commitments can only be recomputed."""
    import ast, pathlib
    src = ast.parse(pathlib.Path("contracts/agent_appeals_reviewer.py").read_text())
    fn = [n for c in src.body if isinstance(c, ast.ClassDef) for n in c.body if isinstance(n, ast.FunctionDef) and n.name == "resolve_appeal"][0]
    names = [a.arg for a in fn.args.args]
    assert not [n for n in names if "hash" in n or "commit" in n]
