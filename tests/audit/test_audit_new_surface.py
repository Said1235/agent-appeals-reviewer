"""Universal audit — tests against the NEW surface of this variant (agent registry, version binding, track record) and the protocol's
cross-cutting questions. Production code is never modified. Test IDs (A-xx) are referenced by audit/AUDIT_TEST_RESULTS.md."""
import itertools
import json

import pytest
import helpers as H
from helpers import oracle


# ---------------------------------------------------------------- A-01 track record is not Sybil-resistant (CONFIRMED weakness, see F-A1)
@pytest.mark.xfail(strict=True, reason="F-A1 CONFIRMED: the per-agent track record can be inflated by an operator-controlled agent + subject")
def test_A01_track_record_cannot_be_farmed_by_self_dealing(world):
    """Secure expectation: an agent cannot raise its own 'upheld' count by deciding against sock-puppet subjects that appeal weakly."""
    for i in range(5):
        sock = world.A(0xD0 + i)
        cid = world.record(subject=sock, content=f"sock-puppet decision {i}")
        world.appeal(cid, who=sock)
        world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
        world.resolve(cid, content=f"sock-puppet decision {i}")
    rec = world.c.get_agent_record(world.mod)
    assert rec["upheld"] == 0, f"agent farmed {rec['upheld']} 'upheld' outcomes against its own sock puppets"


def test_A01b_decisions_counter_counts_unappealed_decisions_so_ratios_are_selection_biased(world):
    for _ in range(4):
        world.record()
    cid = world.full_case({"SPAM": H.NOT, "HARASSMENT": H.NOT})
    world.resolve(cid)
    rec = world.c.get_agent_record(world.mod)
    assert rec["decisions"] == 5 and rec["reversed"] == 1       # 1 reversal of 5 decisions, but only 1 decision was ever reviewed


# ---------------------------------------------------------------- A-02 lifecycle of agents vs pending cases
def test_A02_deregistered_agent_pending_case_still_resolves_and_is_counted(world, direct_vm):
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.NOT})
    with world.as_(world.owner):
        world.c.deregister_agent(world.mod)
    world.resolve(cid)
    rec = world.c.get_agent_record(world.mod)
    assert world.case(cid)["state"] == "DECISION_UPHELD" and rec["registered"] is False and rec["upheld"] == 1
    with direct_vm.expect_revert("NOT_AGENT"):
        world.record()                                          # but it can no longer take NEW decisions


def test_A03_agents_cannot_register_themselves_or_edit_their_own_record(world, direct_vm):
    for fn in (lambda: world.c.register_agent(world.mod2, "x1"), lambda: world.c.deregister_agent(world.mod)):
        with world.as_(world.mod), direct_vm.expect_revert("NOT_OWNER"):
            fn()
    assert world.c.get_agent_record(world.mod)["version"] == "agent-1.0"


def test_A04_version_label_is_an_unauthenticated_owner_claim(world):
    """INFORMATIONAL (F-A2): two agents (or two different code bases) can carry the same label; the contract cannot verify what the label means."""
    with world.as_(world.owner):
        world.c.register_agent(world.mod2, "agent-1.0")
    a, b = world.record(), world.record(who=world.mod2)
    assert world.case(a)["agent_version"] == world.case(b)["agent_version"] == "agent-1.0"
    assert world.case(a)["agent"] != world.case(b)["agent"]


@pytest.mark.parametrize("hostile", ["x" * 300_000, "a" * 33, "<script>", "a b", "\u202e", "a\x00b"])
def test_A05_hostile_version_labels_are_rejected_cheaply(bare, direct_vm, hostile):
    with bare.as_(bare.owner), direct_vm.expect_revert("BAD_VERSION_LABEL"):
        bare.c.register_agent(bare.mod, hostile)


# ---------------------------------------------------------------- A-06 evaluated source == committed source (end-to-end)
def test_A06_the_content_sent_to_the_model_is_exactly_the_content_that_was_committed(world):
    """Rebuild the decision commitment from the fields found INSIDE the prompt the model actually receives; it must equal the stored one."""
    import genlayer.nondet as nd
    cid = world.full_case()
    seen, orig = [], nd.exec_prompt
    nd.exec_prompt = lambda p, **k: (seen.append(p), orig(p, **k))[1]
    try:
        world.resolve(cid)
    finally:
        nd.exec_prompt = orig
    data = json.loads(seen[0].split("\n")[-3])
    c = world.case(cid)
    evidence = [(e["ref"].split(":", 1)[1], e["description"], e["content"]) for e in data["agent_evidence"]]
    rebuilt = H.commit("AR1/decision", [world.addr, str(cid), c["subject"], c["agent"], data["agent"]["version"], c["policy_hash"], str(data["original_decision"]["rank"]),
                                         ",".join(data["alleged_rule_ids"]), data["agent"]["reason_code"], data["original_content"], data["conversation_context"],
                                         data["agent"]["rationale"], H.canon_evidence(evidence)])
    assert rebuilt == c["decision_commitment"]
    assert H.canon_policy_hash(data["policy"]) == c["policy_hash"]                 # the policy in the prompt is the committed one


def test_A07_persisted_result_equals_the_consensus_result_and_the_outcome_is_derived_from_it(world):
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.IND})
    world.resolve(cid)
    leader_result = world.vm._captured_validators[-1][0]
    c = world.case(cid)
    assert leader_result == {"status": "OK", "findings": c["findings"]}             # persisted findings == what consensus accepted, byte for byte
    caps = {r["id"]: r["max_severity"] for r in H.RULES}
    exp = oracle({f["rule_id"]: f["finding"] for f in c["findings"]}, c["severity"], caps)
    assert c["outcome"] == exp[0] and c["final_rank"] == (exp[1] if exp[0] != "INDETERMINATE" else -1)
    assert c["result_commitment"] == H.commit("AR1/result", [world.addr, str(cid), c["decision_commitment"], c["appeal_commitment"], c["policy_hash"], H.canon(c["findings"]), c["outcome"], str(max(c["final_rank"], 0))])


# ---------------------------------------------------------------- A-08 thresholds: below / at / above EVERY cap, exhaustively
@pytest.mark.parametrize("cap,sev", list(itertools.product(range(1, 5), range(1, 5))))
def test_A08_severity_cap_boundary_is_exact_for_every_pair(world, cap, sev):
    caps = {"R0": cap}
    out = world.module._derive_outcome([H.finding("R0", "VIOLATION_ESTABLISHED", "DIRECT_TEXT_MATCH")], sev, caps)
    assert out == (("DECISION_UPHELD", sev) if sev <= cap else ("DECISION_MODIFIED", cap))


# ---------------------------------------------------------------- A-09 concurrency: a stale resolution can neither overwrite nor double-count
def test_A09_interleaved_resolution_cannot_double_count_the_track_record(world):
    import genlayer.vm as gvm
    cid = world.full_case({"SPAM": H.NOT, "HARASSMENT": H.NOT})
    orig, fired = gvm.run_nondet_default, {"v": False}

    def interleaved(lf, vf):
        res = orig(lf, vf)
        if not fired["v"]:
            fired["v"] = True
            world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
            world.resolve(cid, who=world.mod)
        return res
    gvm.run_nondet_default = interleaved
    try:
        with pytest.raises(Exception, match="INVALID_STATE"):
            world.resolve(cid)
    finally:
        gvm.run_nondet_default = orig
    rec = world.c.get_agent_record(world.mod)
    assert world.case(cid)["state"] == "DECISION_UPHELD" and (rec["upheld"], rec["reversed"]) == (1, 0)


# ---------------------------------------------------------------- A-10 strict mocks: no unused / mis-configured mock in the key flows
def test_A10_strict_mocks_key_flow(world):
    world.vm.strict_mocks = True
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.NOT})
    world.resolve(cid)
    assert world.vm.run_validator() is True
    world.vm.clear_mocks()                                                          # would raise RuntimeWarning (-> error) for an unused mock


# ---------------------------------------------------------------- A-11 replay / duplicate decision
def test_A11_identical_decisions_create_distinct_cases_and_do_not_share_state(world):
    ids = [world.record() for _ in range(3)]
    assert ids == [1, 2, 3]
    assert len({world.case(i)["decision_commitment"] for i in ids}) == 3
    world.appeal(1)
    assert [world.case(i)["state"] for i in ids] == ["APPEAL_SUBMITTED", "DECISION_RECORDED", "DECISION_RECORDED"]
