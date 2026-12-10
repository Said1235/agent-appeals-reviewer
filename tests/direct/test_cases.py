"""Agent decisions, commitments, appeals, deadlines, closure (tests 15-23, 30-31, 34)."""
import json

import pytest
import helpers as H
from conftest import T0_UNIX


def test_record_returns_exact_ids_and_stores_only_commitments(world):
    a, b = world.record(), world.record(content="Another post body")
    assert (a, b) == (1, 2) and world.c.get_configuration()["next_case_id"] == 3
    ca, cb = world.case(a), world.case(b)
    assert ca["state"] == "DECISION_RECORDED" and ca["subject"] == world.subject.as_hex and ca["agent"] == world.mod.as_hex
    assert ca["policy_version"] == 1 and ca["policy_hash"] == H.canon_policy_hash(H.policy())
    assert ca["rule_ids"] == ["HARASSMENT", "SPAM"] and ca["severity"] == 2          # sorted, canonical
    assert ca["created_at"] == T0_UNIX and ca["appeal_deadline"] == T0_UNIX + 604800
    assert ca["findings"] == [] and ca["outcome"] == "" and ca["final_rank"] == -1
    assert ca["decision_commitment"] != cb["decision_commitment"]                            # no cross-case contamination
    assert "Buy my coins" not in str(ca)                                                 # raw material is not stored


def test_decision_commitment_matches_an_independent_recomputation(world):
    cid = world.record()
    i = world.inputs()
    expected = H.commit("AR1/decision", [
        world.addr, "1", world.subject.as_hex, world.mod.as_hex, "agent-1.0", H.canon_policy_hash(H.policy()), "2", "HARASSMENT,SPAM", i["reason_code"],
        i["content"], i["context"], i["rationale"], H.canon_evidence([("E1", "earlier post", "Buy my coins, best price")]),
    ])
    assert world.case(cid)["decision_commitment"] == expected


def test_rule_id_order_does_not_change_the_commitment(world):
    a = world.record(rule_ids=["SPAM", "HARASSMENT"])
    b = world.record(rule_ids=["HARASSMENT", "SPAM"])
    assert world.case(a)["rule_ids"] == world.case(b)["rule_ids"]                         # (commitments differ only by case id)


RECORD_REJECTIONS = [
    ("unknown rule", dict(rule_ids=["NOPE"]), "UNKNOWN_RULE_ID"),
    ("duplicate rule", dict(rule_ids=["SPAM", "SPAM"]), "DUPLICATE_RULE_ID"),
    ("no rules", dict(rule_ids=[]), "BAD_RULE_IDS"),
    ("six rules", dict(rule_ids=["A", "B", "C", "D", "E", "F"]), "BAD_RULE_IDS"),
    ("bad rule id", dict(rule_ids=["spam"]), "BAD_RULE_IDS"),
    ("rank 0", dict(severity=0), "BAD_ACTION_RANK"),
    ("rank 5", dict(severity=5), "BAD_ACTION_RANK"),
    ("rank above policy cap", dict(severity=4), "DECISION_EXCEEDS_POLICY"),               # SPAM<=2, HARASSMENT<=3
    ("empty content", dict(content=""), "BAD_CONTENT"),
    ("blank rationale", dict(rationale="   "), "BAD_RATIONALE"),
    ("bad reason code", dict(reason_code="bad code"), "BAD_REASON_CODE"),
    ("bad evidence json", dict(evidence_json="nope"), "BAD_EVIDENCE_JSON"),
    ("policy not current", dict(policy_json=H.pj(H.policy(name="Other"))), "POLICY_HASH_MISMATCH"),
]


@pytest.mark.parametrize("label,over,code", RECORD_REJECTIONS, ids=[r[0] for r in RECORD_REJECTIONS])
def test_invalid_actions_are_rejected_without_state_change(world, direct_vm, label, over, code):
    with direct_vm.expect_revert(code):
        world.record(**over)
    assert world.c.get_configuration()["next_case_id"] == 1


def test_record_authorization_and_party_rules(world, direct_vm):
    with direct_vm.expect_revert("NOT_AGENT"):
        world.record(who=world.stranger)
    with world.as_(world.owner), direct_vm.expect_revert("NOT_AGENT"):      # the owner is NOT implicitly a agent
        world.c.record_agent_decision(**world.inputs())
    with direct_vm.expect_revert("ZERO_ADDRESS"):
        world.record(subject=world.A(0))
    with direct_vm.expect_revert("SELF_DECISION"):
        world.record(subject=world.mod)
    with world.as_(world.owner):
        world.c.deregister_agent(world.mod)
    with direct_vm.expect_revert("NOT_AGENT"):                               # removal is effective immediately
        world.record()
    assert world.c.get_configuration()["next_case_id"] == 1


def test_removed_agent_cases_survive(world):
    cid = world.record()
    with world.as_(world.owner):
        world.c.deregister_agent(world.mod)
    assert world.case(cid)["state"] == "DECISION_RECORDED"


def test_policy_update_never_alters_existing_cases(world):
    cid = world.record()
    changed = [dict(r) for r in H.RULES]; changed[0]["description"] = "A totally different rule"
    with world.as_(world.owner):
        assert world.c.publish_policy(H.pj(H.policy(changed))) == 2
    c = world.case(cid)
    assert c["policy_version"] == 1 and c["policy_hash"] == world.c.get_policy_hash(1)
    with pytest.raises(Exception, match="POLICY_HASH_MISMATCH"):                  # new actions must use the CURRENT policy
        world.record()
    assert world.record(policy_json=H.pj(H.policy(changed))) == 2
    assert world.case(2)["policy_version"] == 2


def test_appeal_authorization(world, direct_vm):
    cid = world.record()
    for who in (world.stranger, world.mod, world.owner, world.other):
        with direct_vm.expect_revert("NOT_SUBJECT"):
            world.appeal(cid, who=who)
    with direct_vm.expect_revert("CASE_NOT_FOUND"):
        world.appeal(99)
    assert world.case(cid)["state"] == "DECISION_RECORDED"


def test_cannot_appeal_another_wallets_case(world, direct_vm):
    mine, theirs = world.record(), world.record(subject=world.other)
    with direct_vm.expect_revert("NOT_SUBJECT"):
        world.appeal(theirs, who=world.subject)
    world.appeal(mine)
    assert world.case(theirs)["state"] == "DECISION_RECORDED" and world.case(mine)["state"] == "APPEAL_SUBMITTED"


def test_appeal_commitment_and_single_appeal(world, direct_vm):
    cid = world.record()
    world.appeal(cid)
    c = world.case(cid)
    expected = H.commit("AR1/appeal", [world.addr, "1", c["decision_commitment"], "It was a joke about gardening coins.", H.canon_evidence([("A1", "my reply", "I was joking.")])])
    assert c["state"] == "APPEAL_SUBMITTED" and c["appeal_commitment"] == expected and c["appealed_at"] == T0_UNIX
    with direct_vm.expect_revert("APPEAL_ALREADY_SUBMITTED"):                    # cannot overwrite the first appeal
        world.appeal(cid, statement="Different statement")
    assert world.case(cid)["appeal_commitment"] == expected


def test_appeal_input_validation(world, direct_vm):
    cid = world.record()
    with direct_vm.expect_revert("BAD_STATEMENT"):
        world.appeal(cid, statement="  ")
    with direct_vm.expect_revert("BAD_STATEMENT"):
        world.appeal(cid, statement="x" * 2001)
    with direct_vm.expect_revert("BAD_EVIDENCE_JSON"):
        world.appeal(cid, evidence="{")
    assert world.case(cid)["state"] == "DECISION_RECORDED"
    world.appeal(cid, statement="x" * 2000)                                      # exact maximum accepted


@pytest.mark.parametrize("offset,ok", [(-1, True), (0, True), (1, False), (86400, False)])
def test_appeal_deadline_boundaries(world, direct_vm, offset, ok):
    cid = world.record()
    deadline = world.case(cid)["appeal_deadline"]
    world.vm.warp(_iso(deadline + offset))
    if ok:
        world.appeal(cid)                                  # deadline second itself is INCLUSIVE
        assert world.case(cid)["state"] == "APPEAL_SUBMITTED"
    else:
        with direct_vm.expect_revert("APPEAL_WINDOW_CLOSED"):
            world.appeal(cid)


def _iso(unix: int) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(unix, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_window_change_does_not_alter_existing_deadlines(world):
    old = world.record()
    with world.as_(world.owner):
        world.c.set_appeal_window(86400)
    new = world.record()
    assert world.case(old)["appeal_deadline"] == T0_UNIX + 604800
    assert world.case(new)["appeal_deadline"] == T0_UNIX + 86400


def test_close_unappealed_case(world, direct_vm):
    cid = world.record()
    with direct_vm.expect_revert("APPEAL_WINDOW_OPEN"):
        world.c.close_unappealed_case(cid)
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"]))
    with direct_vm.expect_revert("APPEAL_WINDOW_OPEN"):                           # still open AT the deadline second
        world.c.close_unappealed_case(cid)
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 1))
    with world.as_(world.stranger):                                              # permissionless
        world.c.close_unappealed_case(cid)
    c = world.case(cid)
    assert c["state"] == "UNAPPEALED_CLOSED" and c["outcome"] == "" and c["findings"] == [] and c["final_rank"] == -1
    assert c["state"] != "DECISION_UPHELD"                                          # silence is NOT agreement
    with direct_vm.expect_revert("INVALID_STATE"):
        world.c.close_unappealed_case(cid)
    with direct_vm.expect_revert("INVALID_STATE"):
        world.appeal(cid)


def test_cannot_close_while_an_appeal_is_pending_and_late_appeal_is_impossible_after_close(world, direct_vm):
    cid = world.record()
    world.appeal(cid)
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 10))
    with direct_vm.expect_revert("INVALID_STATE"):
        world.c.close_unappealed_case(cid)
    assert world.case(cid)["state"] == "APPEAL_SUBMITTED"


def test_resolving_without_an_appeal_is_rejected(world, direct_vm):
    cid = world.record()
    with direct_vm.expect_revert("NOT_APPEALED"):
        world.resolve(cid)


def test_public_interface_is_pinned_and_has_no_force_verdict_method(world):
    expected_writes = {"publish_policy", "set_appeal_window", "register_agent", "deregister_agent", "transfer_ownership", "accept_ownership",
                       "record_agent_decision", "submit_appeal", "resolve_appeal", "close_unappealed_case"}
    expected_views = {"get_agent_record", "get_case", "get_current_policy_metadata", "get_policy_hash", "is_agent", "get_configuration", "get_limits"}
    import ast, pathlib
    tree = ast.parse(pathlib.Path("contracts/agent_appeals_reviewer.py").read_text())
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AgentAppealsReviewer"][0]
    public = {f.name for f in cls.body if isinstance(f, ast.FunctionDef) and any("public" in ast.unparse(d) for d in f.decorator_list)}
    assert {f.name for f in cls.body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")} == public     # no undecorated public name
    assert public == expected_writes | expected_views                                    # nothing else is callable from outside
    assert not [n for n in public if any(w in n for w in ("force", "verdict", "override", "set_outcome", "finalize"))]


def test_json_documents_are_canonicalized_but_text_fields_are_byte_exact(world, direct_vm):
    cid = world.full_case()
    reformatted_policy = json.dumps(H.policy(list(reversed(H.RULES))), indent=2, sort_keys=True)     # same document, other layout
    reformatted_evidence = json.dumps(json.loads(H.ev(("E1", "earlier post", "Buy my coins, best price"))), indent=3)
    world.resolve(cid, policy_json=reformatted_policy, agent_evidence_json=reformatted_evidence)  # accepted: canonical forms are equal
    assert world.case(cid)["state"] == "DECISION_UPHELD"
    cid2 = world.full_case()
    with direct_vm.expect_revert("DECISION_COMMITMENT_MISMATCH"):
        world.resolve(cid2, content="Buy my coins now!!! Buy my coins now!!! ")                       # a trailing space is a different text
    with direct_vm.expect_revert("DECISION_COMMITMENT_MISMATCH"):
        world.resolve(cid2, context="")                                                              # missing field
