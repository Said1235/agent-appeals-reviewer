"""The two functional changes of this variant: (1) the agent VERSION that took a decision is registered, bound into the decision commitment
and shown to the reviewing validators; (2) every agent has a track record of accepted appeal outcomes."""
import json

import pytest
import helpers as H


@pytest.mark.parametrize("label", ["", " ", "v 1", "v:1", "v/1", "é1", "x" * 33, "ver\n1", "-v1", "_v1", ".v1", "a;b"])
def test_invalid_version_labels_are_rejected(bare, direct_vm, label):
    with bare.as_(bare.owner), direct_vm.expect_revert("BAD_VERSION_LABEL"):
        bare.c.register_agent(bare.mod, label)
    assert bare.c.is_agent(bare.mod) is False


@pytest.mark.parametrize("label", ["a", "triage-bot-2.1", "Agent_7.0.1-rc1", "x" * 32])
def test_valid_version_labels(bare, label):
    with bare.as_(bare.owner):
        bare.c.register_agent(bare.mod, label)
    assert bare.c.get_agent_record(bare.mod)["version"] == label


def test_only_the_owner_registers_agents_and_unknown_agents_have_no_record(bare, direct_vm):
    with bare.as_(bare.stranger), direct_vm.expect_revert("NOT_OWNER"):
        bare.c.register_agent(bare.mod, "v1")
    with direct_vm.expect_revert("AGENT_NOT_FOUND"):
        bare.c.get_agent_record(bare.mod)


def test_decision_records_and_binds_the_agent_version(world):
    cid = world.record()
    c = world.case(cid)
    assert c["agent_version"] == "agent-1.0" and world.c.get_agent_record(world.mod)["decisions"] == 1
    with world.as_(world.owner):                                    # the agent is upgraded
        world.c.deregister_agent(world.mod)
        world.c.register_agent(world.mod, "agent-2.0")
    cid2 = world.record()
    c2 = world.case(cid2)
    assert c2["agent_version"] == "agent-2.0" and c2["decision_commitment"] != c["decision_commitment"]
    assert world.case(cid)["agent_version"] == "agent-1.0"          # history is never rewritten by an upgrade


def test_old_decision_still_resolves_after_the_agent_is_upgraded(world):
    cid = world.full_case()
    with world.as_(world.owner):
        world.c.deregister_agent(world.mod)
        world.c.register_agent(world.mod, "agent-9.9")
    world.resolve(cid)
    assert world.case(cid)["state"] == "DECISION_UPHELD" and world.case(cid)["agent_version"] == "agent-1.0"


def test_the_reviewing_prompt_names_the_agent_version(world):
    import genlayer.nondet as nd
    seen, orig = [], nd.exec_prompt
    nd.exec_prompt = lambda p, **k: (seen.append(p), orig(p, **k))[1]
    try:
        cid = world.full_case()
        world.resolve(cid)
    finally:
        nd.exec_prompt = orig
    data = json.loads(seen[0].split("\n")[-3])
    assert data["agent"]["version"] == "agent-1.0"


def test_reregistration_keeps_the_track_record_and_updates_only_the_version(world, direct_vm):
    cid = world.full_case({"SPAM": H.NOT, "HARASSMENT": H.NOT})
    world.resolve(cid)
    with world.as_(world.owner):
        world.c.deregister_agent(world.mod)
    rec = world.c.get_agent_record(world.mod)
    assert rec["registered"] is False and rec["decisions"] == 1 and rec["reversed"] == 1
    with world.as_(world.owner):
        world.c.register_agent(world.mod, "agent-3.0")
        with direct_vm.expect_revert("ALREADY_REGISTERED"):
            world.c.register_agent(world.mod, "agent-4.0")
    rec = world.c.get_agent_record(world.mod)
    assert rec == {"registered": True, "version": "agent-3.0", "decisions": 1, "upheld": 0, "reversed": 1, "modified": 0, "indeterminate": 0}


@pytest.mark.parametrize("spec,field", [
    ({"SPAM": H.EST, "HARASSMENT": H.NOT}, "upheld"),
    ({"SPAM": H.NOT, "HARASSMENT": H.NOT}, "reversed"),
    ({"SPAM": H.NOT, "HARASSMENT": H.IND}, "indeterminate"),
])
def test_track_record_counts_each_accepted_outcome_exactly_once(world, direct_vm, spec, field):
    cid = world.full_case(spec)
    world.resolve(cid)
    rec = world.c.get_agent_record(world.mod)
    assert rec[field] == 1 and rec["decisions"] == 1 and sum(rec[k] for k in ("upheld", "reversed", "modified", "indeterminate")) == 1
    with direct_vm.expect_revert("INVALID_STATE"):                   # a repeated resolution cannot count twice
        world.resolve(cid)
    assert world.c.get_agent_record(world.mod) == rec


def test_modified_outcome_is_counted(world):
    rules = [{**H.RULES[0], "max_severity": 1}, {**H.RULES[1], "max_severity": 3}] + H.RULES[2:]
    pj = H.pj(H.policy(rules))
    with world.as_(world.owner):
        world.c.publish_policy(pj)
    cid = world.record(policy_json=pj)
    world.appeal(cid)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    world.resolve(cid, policy_json=pj)
    assert world.c.get_agent_record(world.mod)["modified"] == 1


def test_failures_and_closures_never_touch_the_track_record(world, direct_vm):
    cid = world.full_case()
    before = world.c.get_agent_record(world.mod)
    world.mock("garbage")
    with direct_vm.expect_revert("LLM_UNUSABLE"):
        world.resolve(cid)
    with direct_vm.expect_revert("DECISION_COMMITMENT_MISMATCH"):
        world.resolve(cid, content="tampered")
    with direct_vm.expect_revert("BAD_CONTENT"):
        world.record(content="")
    assert world.c.get_agent_record(world.mod) == before
    other = world.record()
    from test_cases import _iso
    world.vm.warp(_iso(world.case(other)["appeal_deadline"] + 1))
    with world.as_(world.stranger):
        world.c.close_unappealed_case(other)
    rec = world.c.get_agent_record(world.mod)
    assert rec["decisions"] == 2 and sum(rec[k] for k in ("upheld", "reversed", "modified", "indeterminate")) == 0   # silence is not an outcome
