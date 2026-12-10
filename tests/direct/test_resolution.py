"""Recovery-bundle verification, adjudication, outcome matrix, failure safety (tests 24-32, 42)."""
import json

import pytest
import helpers as H

CASE_RULES = ["HARASSMENT", "SPAM"]  # caps: HARASSMENT 3, SPAM 2 ; original rank 2


def test_happy_path_stores_only_the_accepted_result(world, direct_vm):
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.NOT})
    world.resolve(cid)
    c = world.case(cid)
    assert c["state"] == "DECISION_UPHELD" and c["outcome"] == "DECISION_UPHELD" and c["final_rank"] == 2
    assert c["findings"] == [H.finding("HARASSMENT", "VIOLATION_NOT_ESTABLISHED", "NO_POLICY_MATCH"), H.finding("SPAM", "VIOLATION_ESTABLISHED", "DIRECT_TEXT_MATCH")]
    assert c["resolver"] == world.stranger.as_hex and c["resolved_at"] > 0
    expected = H.commit("AR1/result", [world.addr, "1", c["decision_commitment"], c["appeal_commitment"], c["policy_hash"], H.canon(c["findings"]), "DECISION_UPHELD", "2"])
    assert c["result_commitment"] == expected                                          # the full result is bound by a hash
    assert direct_vm.run_validator() is True                                           # validator got the leader's real result


def test_resolution_is_permissionless_and_the_resolver_cannot_change_the_outcome(world):
    outcomes = set()
    for who in ("stranger", "mod", "subject", "owner"):
        cid = world.full_case({"SPAM": H.NOT, "HARASSMENT": H.NOT})
        world.resolve(cid, who=getattr(world, who))
        outcomes.add(world.case(cid)["outcome"])
    assert outcomes == {"DECISION_REVERSED"}                                              # same record, same outcome, any caller


def test_terminal_cases_cannot_be_resolved_twice(world, direct_vm):
    cid = world.full_case()
    world.resolve(cid)
    before = world.case(cid)
    world.mock(H.reply_for({"SPAM": H.NOT, "HARASSMENT": H.NOT}))                      # a different later answer must not matter
    with direct_vm.expect_revert("INVALID_STATE"):
        world.resolve(cid)
    assert world.case(cid) == before


BUNDLE_TAMPERING = [
    ("content changed by one char", dict(content="Buy my coins now!!! Buy my coins now!!"), "DECISION_COMMITMENT_MISMATCH"),
    ("context changed", dict(context="Thread about cooking."), "DECISION_COMMITMENT_MISMATCH"),
    ("rationale changed", dict(rationale="Repeated promotion in a gardening thread"), "DECISION_COMMITMENT_MISMATCH"),
    ("agent evidence replaced", dict(agent_evidence_json=H.ev(("E1", "earlier post", "Something else"))), "DECISION_COMMITMENT_MISMATCH"),
    ("agent evidence id renamed", dict(agent_evidence_json=H.ev(("E2", "earlier post", "Buy my coins, best price"))), "DECISION_COMMITMENT_MISMATCH"),
    ("agent evidence dropped", dict(agent_evidence_json=H.NO_EV), "DECISION_COMMITMENT_MISMATCH"),
    ("newer policy supplied", dict(policy_json=H.pj(H.policy(name="Newer policy"))), "POLICY_HASH_MISMATCH"),
    ("policy rule edited", dict(policy_json=H.pj(H.policy([{**H.RULES[0], "violation_criteria": "Anything."}] + H.RULES[1:]))), "POLICY_HASH_MISMATCH"),
    ("appeal statement changed", dict(appeal_statement="It was a joke about gardening coins!"), "APPEAL_COMMITMENT_MISMATCH"),
    ("appeal evidence replaced", dict(appeal_evidence_json=H.ev(("A1", "my reply", "I was NOT joking."))), "APPEAL_COMMITMENT_MISMATCH"),
    ("appeal evidence dropped", dict(appeal_evidence_json=H.NO_EV), "APPEAL_COMMITMENT_MISMATCH"),
]


@pytest.mark.parametrize("label,over,code", BUNDLE_TAMPERING, ids=[b[0] for b in BUNDLE_TAMPERING])
def test_mismatched_bundle_is_rejected_before_any_llm_call(world, direct_vm, label, over, code):
    cid = world.full_case()
    calls = []
    import genlayer.nondet as nd
    orig = nd.exec_prompt
    nd.exec_prompt = lambda prompt, **kw: (calls.append(prompt), orig(prompt, **kw))[1]
    try:
        before = world.case(cid)
        with direct_vm.expect_revert(code):
            world.resolve(cid, **over)
    finally:
        nd.exec_prompt = orig
    assert calls == []                                                                  # a bad bundle never reaches the prompt
    assert world.case(cid) == before and world.case(cid)["state"] == "APPEAL_SUBMITTED"


def test_a_bundle_cannot_be_replayed_for_a_different_case(world, direct_vm):
    one, two = world.full_case(), None
    two = world.record()                                                                # identical material, different case id
    world.appeal(two)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    assert world.case(one)["decision_commitment"] != world.case(two)["decision_commitment"]
    world.resolve(two)
    assert world.case(one)["state"] == "APPEAL_SUBMITTED"                               # resolving #2 never touches #1
    assert world.case(two)["state"] == "DECISION_UPHELD"


def test_resolving_an_unknown_case_fails(world, direct_vm):
    for cid in (0, 5, -1, 10**30):
        with direct_vm.expect_revert("CASE_NOT_FOUND"):
            world.resolve(cid)


# ---------------------------------------------------------------- outcome matrix (through the full contract)
# original rank 2; caps: HARASSMENT=3, SPAM=2
MATRIX = [
    ({"SPAM": H.EST, "HARASSMENT": H.EST}, "DECISION_UPHELD", "DECISION_UPHELD", 2),
    ({"SPAM": H.EST, "HARASSMENT": H.NOT}, "DECISION_UPHELD", "DECISION_UPHELD", 2),
    ({"SPAM": H.NOT, "HARASSMENT": H.EST}, "DECISION_UPHELD", "DECISION_UPHELD", 2),
    ({"SPAM": H.NOT, "HARASSMENT": H.NOT}, "DECISION_REVERSED", "DECISION_REVERSED", 0),
    ({"SPAM": H.NOT, "HARASSMENT": H.IND}, "INDETERMINATE", "APPEAL_INDETERMINATE", -1),
    ({"SPAM": H.IND, "HARASSMENT": H.IND}, "INDETERMINATE", "APPEAL_INDETERMINATE", -1),
    ({"SPAM": H.EST, "HARASSMENT": H.IND}, "DECISION_UPHELD", "DECISION_UPHELD", 2),       # established rule alone justifies the action
    ({"SPAM": H.IND, "HARASSMENT": H.EST}, "DECISION_UPHELD", "DECISION_UPHELD", 2),
]


@pytest.mark.parametrize("spec,outcome,state,rank", MATRIX, ids=[f"{i}" for i in range(len(MATRIX))])
def test_decision_matrix_end_to_end(world, spec, outcome, state, rank):
    cid = world.full_case(spec)
    world.resolve(cid)
    c = world.case(cid)
    assert (c["outcome"], c["state"], c["final_rank"]) == (outcome, state, rank)


def _derive(world, findings, rank, caps):
    return world.module._derive_outcome([H.finding(r, v[0], v[1]) for r, v in findings.items()], rank, caps)


DERIVE = [  # (findings, original rank, caps, expected)
    ({"A": H.EST}, 3, {"A": 2}, ("DECISION_MODIFIED", 2)),                                  # exceeds the established cap
    ({"A": H.EST}, 2, {"A": 2}, ("DECISION_UPHELD", 2)),
    ({"A": H.EST}, 1, {"A": 2}, ("DECISION_UPHELD", 1)),                                    # lighter than allowed is still upheld
    ({"A": H.EST, "B": H.NOT}, 4, {"A": 2, "B": 4}, ("DECISION_MODIFIED", 2)),             # a NOT-established rule never raises the cap
    ({"A": H.EST, "B": H.IND}, 4, {"A": 2, "B": 4}, ("INDETERMINATE", 0)),               # B could raise the supported rank -> unknown
    ({"A": H.EST, "B": H.IND}, 4, {"A": 2, "B": 2}, ("DECISION_MODIFIED", 2)),             # B cannot raise it -> derivable
    ({"A": H.EST, "B": H.IND}, 3, {"A": 3, "B": 2}, ("DECISION_UPHELD", 3)),
    ({"A": H.NOT, "B": H.NOT}, 4, {"A": 4, "B": 4}, ("DECISION_REVERSED", 0)),
    ({"A": H.NOT, "B": H.IND}, 1, {"A": 4, "B": 4}, ("INDETERMINATE", 0)),
    ({"A": H.EST, "B": H.EST, "C": H.NOT}, 4, {"A": 1, "B": 3, "C": 4}, ("DECISION_MODIFIED", 3)),
    ({"A": H.EST, "B": H.IND, "C": H.IND}, 4, {"A": 3, "B": 3, "C": 4}, ("INDETERMINATE", 0)),
]


@pytest.mark.parametrize("findings,rank,caps,expected", DERIVE, ids=[f"d{i}" for i in range(len(DERIVE))])
def test_derive_outcome_matrix(world, findings, rank, caps, expected):
    assert _derive(world, findings, rank, caps) == expected


def test_modified_outcome_end_to_end(world):
    """Original rank 2 recorded for HARASSMENT(cap 3)+SPAM(cap 2); policy where only a cap-1 rule is established."""
    rules = [{**H.RULES[0], "max_severity": 1}, {**H.RULES[1], "max_severity": 3}] + H.RULES[2:]
    with world.as_(world.owner):
        world.c.publish_policy(H.pj(H.policy(rules)))
    kw = dict(policy_json=H.pj(H.policy(rules)))
    cid = world.record(**kw)
    world.appeal(cid)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    world.resolve(cid, policy_json=kw["policy_json"])
    c = world.case(cid)
    assert (c["outcome"], c["state"], c["final_rank"]) == ("DECISION_MODIFIED", "DECISION_MODIFIED", 1)


# ---------------------------------------------------------------- failures never finalize
BAD_REPLIES = [
    ("prose", "I cannot comply"),
    ("empty", ""),
    ("json but no findings key", '{"verdict":"DECISION_UPHELD"}'),
    ("extra top-level key (overall verdict)", json.dumps({"findings": [H.finding("SPAM", *H.EST), H.finding("HARASSMENT", *H.NOT)], "verdict": "DECISION_UPHELD"})),
    ("missing rule finding", H.reply([H.finding("SPAM", *H.EST)])),
    ("extra rule finding", H.reply([H.finding("SPAM", *H.EST), H.finding("HARASSMENT", *H.NOT), H.finding("THREATS", *H.NOT)])),
    ("duplicate rule finding", H.reply([H.finding("SPAM", *H.EST), H.finding("SPAM", *H.EST)])),
    ("unknown rule id", H.reply([H.finding("SPAM", *H.EST), H.finding("NOPE", *H.NOT)])),
    ("invalid finding value", H.reply([H.finding("SPAM", "MAYBE", "NO_POLICY_MATCH"), H.finding("HARASSMENT", *H.NOT)])),
    ("lowercase finding value", H.reply([H.finding("SPAM", "violation_established", "DIRECT_TEXT_MATCH"), H.finding("HARASSMENT", *H.NOT)])),
    ("invalid reason code", H.reply([H.finding("SPAM", "VIOLATION_ESTABLISHED", "BECAUSE"), H.finding("HARASSMENT", *H.NOT)])),
    ("contradictory finding/reason", H.reply([H.finding("SPAM", "VIOLATION_ESTABLISHED", "NO_POLICY_MATCH"), H.finding("HARASSMENT", *H.NOT)])),
    ("invented evidence id", H.reply([H.finding("SPAM", *H.EST, ["AGT:GHOST"]), H.finding("HARASSMENT", *H.NOT)])),
    ("evidence id without namespace", H.reply([H.finding("SPAM", *H.EST, ["E1"]), H.finding("HARASSMENT", *H.NOT)])),
    ("duplicate evidence refs", H.reply([H.finding("SPAM", *H.EST, ["AGT:E1", "AGT:E1"]), H.finding("HARASSMENT", *H.NOT)])),
    ("extra key in a finding", H.reply([{**H.finding("SPAM", *H.EST), "confidence": 0.9}, H.finding("HARASSMENT", *H.NOT)])),
    ("missing key in a finding", H.reply([{"rule_id": "SPAM", "finding": "VIOLATION_ESTABLISHED"}, H.finding("HARASSMENT", *H.NOT)])),
    ("refs not a list", H.reply([{**H.finding("SPAM", *H.EST), "evidence_refs": "AGT:E1"}, H.finding("HARASSMENT", *H.NOT)])),
    ("duplicate json keys", '{"findings": [], "findings": []}'),
    ("oversized reply", H.reply([H.finding("SPAM", *H.EST), H.finding("HARASSMENT", *H.NOT)]) + " " * 9000),
    ("deeply nested", '{"findings":' + "[" * 100 + "]" * 100 + "}"),
]


@pytest.mark.parametrize("label,text", BAD_REPLIES, ids=[b[0] for b in BAD_REPLIES])
def test_unusable_llm_output_reverts_and_leaves_the_case_pending(world, direct_vm, label, text):
    cid = world.full_case()
    world.mock(text)
    before = world.case(cid)
    with direct_vm.expect_revert("LLM_UNUSABLE"):
        world.resolve(cid)
    assert world.case(cid) == before
    assert before["state"] == "APPEAL_SUBMITTED" and before["findings"] == [] and before["outcome"] == "" and before["result_commitment"] == ""
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))                       # a later retry with the same bundle succeeds
    world.resolve(cid)
    assert world.case(cid)["state"] == "DECISION_UPHELD"


def test_fenced_json_reply_is_accepted_and_refs_are_stored_sorted(world):
    cid = world.full_case()
    refs = ["APL:A1", "AGT:E1"]
    world.mock("```json\n" + H.reply([H.finding("SPAM", *H.EST, refs), H.finding("HARASSMENT", *H.NOT)]) + "\n```")
    world.resolve(cid)
    spam = [f for f in world.case(cid)["findings"] if f["rule_id"] == "SPAM"][0]
    assert spam["evidence_refs"] == ["AGT:E1", "APL:A1"]


def test_llm_provider_failure_is_not_a_verdict(world, direct_vm, monkeypatch):
    cid = world.full_case()
    import genlayer.nondet as nd

    def boom(*a, **k):
        raise nd.NondetException(causes=["provider down"], ctx={})
    monkeypatch.setattr(nd, "exec_prompt", boom)
    with direct_vm.expect_revert("LLM_ERROR"):
        world.resolve(cid)
    assert world.case(cid)["state"] == "APPEAL_SUBMITTED" and world.case(cid)["outcome"] == ""
