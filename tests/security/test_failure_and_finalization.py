"""Phase 11: no failure class becomes a verdict, a closure, or a partial write."""
import pytest
import helpers as H


def full_state(world, n):
    return (world.c.get_configuration(), world.c.get_current_policy_metadata(), [world.case(i) for i in range(1, n + 1)])


FAILURES = {
    "provider unavailable (NondetException)": "nondet",
    "timeout (NondetException)": "nondet",
    "empty reply": "",
    "whitespace reply": "   \n ",
    "invalid json": "{findings: [}",
    "HTTP error page": "<html><h1>502 Bad Gateway</h1></html>",
    "wrong type (array)": "[1,2,3]",
    "valid schema, invalid semantics (unknown rule)": H.reply([H.finding("NOPE", *H.NOT), H.finding("SPAM", *H.NOT)]),
    "valid schema, contradictory finding/reason": H.reply([H.finding("SPAM", "VIOLATION_NOT_ESTABLISHED", "DIRECT_TEXT_MATCH"), H.finding("HARASSMENT", *H.NOT)]),
    "partial findings": H.reply([H.finding("SPAM", *H.NOT)]),
}


@pytest.mark.parametrize("label", list(FAILURES))
def test_no_failure_becomes_a_verdict_a_closure_or_a_partial_write(world, direct_vm, monkeypatch, label):
    other = world.record(subject=world.other)                      # an innocent bystander case must be untouched too
    cid = world.full_case()
    before = full_state(world, 2)
    reply = FAILURES[label]
    import genlayer.nondet as nd
    with monkeypatch.context() as mp:
        if reply == "nondet":
            mp.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["down"], ctx={})))
        else:
            world.mock(reply)
        for _ in range(3):                                         # repeated retries cannot force finalization
            with pytest.raises(Exception) as e:
                world.resolve(cid)
            assert "[LLM_ERROR]" in str(e.value)
            assert full_state(world, 2) == before
    assert world.case(cid)["state"] == "APPEAL_SUBMITTED" and world.case(other)["state"] == "DECISION_RECORDED"


def test_unavailable_model_is_not_evidence_for_either_party(world, direct_vm, monkeypatch):
    cid = world.full_case()
    import genlayer.nondet as nd
    with monkeypatch.context() as mp:
        mp.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["down"], ctx={})))
        with pytest.raises(Exception):
            world.resolve(cid)
    c = world.case(cid)
    assert c["outcome"] == "" and c["findings"] == [] and c["result_commitment"] == "" and c["final_rank"] == -1


def test_second_accepted_verdict_can_never_overwrite_the_first(world, direct_vm):
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.NOT})
    world.resolve(cid)
    first = world.case(cid)
    for spec in ({"SPAM": H.NOT, "HARASSMENT": H.NOT}, {"SPAM": H.IND, "HARASSMENT": H.IND}):
        world.mock(H.reply_for(spec))
        with direct_vm.expect_revert("INVALID_STATE"):
            world.resolve(cid, who=world.mod)
        assert world.case(cid) == first


def test_validator_failure_modes_never_count_as_agreement(world, monkeypatch):
    cid = world.full_case()
    world.resolve(cid)
    import genlayer.nondet as nd
    for exc in (RuntimeError("x"), ValueError("y"), KeyError("z"), nd.NondetException(causes=["t"], ctx={})):
        with monkeypatch.context() as mp:
            mp.setattr(nd, "exec_prompt", lambda *a, _e=exc, **k: (_ for _ in ()).throw(_e))
            try:
                agreed = world.vm.run_validator()
            except Exception:
                agreed = False
        assert agreed is False


def test_a_third_party_cannot_resolve_before_an_appeal_exists_or_close_a_pending_appeal(world, direct_vm):
    cid = world.record()
    with direct_vm.expect_revert("NOT_APPEALED"):
        world.resolve(cid, who=world.stranger)
    world.appeal(cid)
    from test_cases import _iso
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 1))
    with direct_vm.expect_revert("INVALID_STATE"), world.as_(world.stranger):
        world.c.close_unappealed_case(cid)


def test_unavailable_model_cannot_close_a_case(world, monkeypatch, direct_vm):
    cid = world.full_case()
    import genlayer.nondet as nd
    with monkeypatch.context() as mp:
        mp.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["down"], ctx={})))
        with pytest.raises(Exception):
            world.resolve(cid)
    assert world.case(cid)["state"] == "APPEAL_SUBMITTED"
