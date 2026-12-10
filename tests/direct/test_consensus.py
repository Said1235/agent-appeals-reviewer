"""The REAL validator function, exercised through run_validator (tests 38, master prompt section 20-23).
Leader result = what the leader actually returned (or an injected one); validator's own LLM = the CURRENT mock."""
import pytest
import helpers as H

LEADER = {"SPAM": H.EST, "HARASSMENT": H.NOT}


def ok(findings):
    return {"status": "OK", "findings": findings}


def canonical(spec, refs=None):
    refs = refs or {}
    return sorted((H.finding(r, v[0], v[1], sorted(refs.get(r, ()))) for r, v in spec.items()), key=lambda f: f["rule_id"])


@pytest.fixture
def run(world):
    """Resolve once with the LEADER mock, then let the test choose what the validator's own LLM says."""
    cid = world.full_case(LEADER)
    world.resolve(cid)

    _unset = object()

    def _validate(validator_llm, leader_result=_unset, **kw):
        world.mock(validator_llm if isinstance(validator_llm, str) else H.reply_for(validator_llm))
        if leader_result is not _unset:
            kw["leader_result"] = leader_result
        return world.vm.run_validator(**kw)

    return _validate


def test_validator_agrees_with_identical_independent_assessment(run, world):
    assert run(LEADER) is True


def test_validator_receives_the_leaders_actual_result_and_runs_its_own_llm(world):
    cid = world.full_case(LEADER)
    world.resolve(cid)
    import genlayer.nondet as nd
    calls = []
    orig = nd.exec_prompt
    nd.exec_prompt = lambda prompt, **kw: (calls.append(prompt), orig(prompt, **kw))[1]
    try:
        world.mock(H.reply_for(LEADER))
        assert world.vm.run_validator() is True                       # no override: the stored leader result is used
    finally:
        nd.exec_prompt = orig
    assert len(calls) == 1 and "AGENT-APPEAL-ADJUDICATION" in calls[0]   # the validator did its OWN LLM call


@pytest.mark.parametrize("label,validator_spec", [
    ("established vs not established", {"SPAM": H.NOT, "HARASSMENT": H.NOT}),
    ("not established vs indeterminate", {"SPAM": H.EST, "HARASSMENT": H.IND}),
    ("overall outcome flips to REVERSED", {"SPAM": H.NOT, "HARASSMENT": H.NOT}),
    ("same overall outcome, different rule findings", {"SPAM": H.EST, "HARASSMENT": H.EST}),   # both UPHELD, findings differ
])
def test_validator_disagrees_on_any_finding_difference(run, label, validator_spec):
    assert run(validator_spec) is False


def test_same_finding_different_reason_code_disagrees(run):
    other = H.reply([H.finding("SPAM", "VIOLATION_ESTABLISHED", "CONTEXTUAL_MEANING"), H.finding("HARASSMENT", *H.NOT)])
    assert run(other) is False


def test_same_finding_different_evidence_refs_disagrees(run):
    other = H.reply([H.finding("SPAM", *H.EST, ["AGT:E1"]), H.finding("HARASSMENT", *H.NOT)])
    assert run(other) is False


def test_evidence_refs_order_alone_does_not_matter(world):
    cid = world.full_case({"SPAM": H.EST, "HARASSMENT": H.NOT})
    world.mock(H.reply([H.finding("SPAM", *H.EST, ["AGT:E1", "APL:A1"]), H.finding("HARASSMENT", *H.NOT)]))
    world.resolve(cid)
    world.mock(H.reply([H.finding("SPAM", *H.EST, ["APL:A1", "AGT:E1"]), H.finding("HARASSMENT", *H.NOT)]))   # same set, other order
    assert world.vm.run_validator() is True


@pytest.mark.parametrize("label,validator_text", [
    ("validator gets malformed output", "garbage"),
    ("validator gets a missing finding", H.reply([H.finding("SPAM", *H.EST)])),
    ("validator gets an extra finding", H.reply([H.finding("SPAM", *H.EST), H.finding("HARASSMENT", *H.NOT), H.finding("THREATS", *H.NOT)])),
    ("validator gets an invalid evidence id", H.reply([H.finding("SPAM", *H.EST, ["AGT:GHOST"]), H.finding("HARASSMENT", *H.NOT)])),
])
def test_leader_succeeds_but_validator_cannot_reproduce(run, label, validator_text):
    assert run(validator_text) is False                            # leader OK, validator FAILED -> disagree


def test_leader_error_is_never_agreed_with(run):
    assert run(LEADER, leader_error=Exception("boom")) is False


@pytest.mark.parametrize("label,bad_leader", [
    ("not a dict", "DECISION_UPHELD"),
    ("None", None),
    ("empty dict", {}),
    ("overall verdict only (the 'validator checks only the enum' attack)", {"status": "OK", "verdict": "DECISION_UPHELD"}),
    ("unknown status", {"status": "MAYBE", "findings": canonical(LEADER)}),
    ("extra field", {**ok(canonical(LEADER)), "verdict": "DECISION_UPHELD"}),
    ("missing finding", ok(canonical(LEADER)[:1])),
    ("extra finding", ok(canonical(LEADER) + [H.finding("THREATS", *H.NOT)])),
    ("duplicate finding", ok([canonical(LEADER)[0], canonical(LEADER)[0]])),
    ("invalid reason code", ok([H.finding("HARASSMENT", "VIOLATION_NOT_ESTABLISHED", "WHATEVER"), canonical(LEADER)[1]])),
    ("contradictory finding/reason", ok([H.finding("HARASSMENT", "VIOLATION_NOT_ESTABLISHED", "DIRECT_TEXT_MATCH"), canonical(LEADER)[1]])),
    ("invented evidence ref", ok([canonical(LEADER)[0], H.finding("SPAM", *H.EST, ["AGT:GHOST"])])),
    ("unsorted findings (not canonical)", ok(list(reversed(canonical(LEADER))))),
    ("unsorted refs (not canonical)", ok([H.finding("HARASSMENT", *H.NOT), H.finding("SPAM", *H.EST, ["APL:A1", "AGT:E1"])])),
    ("string confidence field", ok([{**canonical(LEADER)[0], "confidence": "high"}, canonical(LEADER)[1]])),
    ("FAILED with unknown code", {"status": "FAILED", "code": "SOMETHING"}),
    ("FAILED with extra key", {"status": "FAILED", "code": "LLM_ERROR", "findings": []}),
])
def test_malformed_leader_results_are_rejected_even_if_the_validator_would_agree(run, label, bad_leader):
    assert run(LEADER, leader_result=bad_leader) is False


def test_leader_declared_failure_requires_the_validator_to_observe_the_same_failure(run):
    failed = {"status": "FAILED", "code": "LLM_UNUSABLE"}
    assert run("garbage", leader_result=failed) is True               # both unusable -> agree on the failure (tx will revert)
    assert run(LEADER, leader_result=failed) is False                 # leader claims failure, validator succeeds -> disagree
    assert run("garbage", leader_result={"status": "FAILED", "code": "LLM_ERROR"}) is False   # different failure category


def test_validator_with_a_different_but_valid_leader_result_disagrees(run):
    other = ok(canonical({"SPAM": H.NOT, "HARASSMENT": H.NOT}))
    assert run(LEADER, leader_result=other) is False                  # leader says REVERSED, validator independently says UPHELD


def test_leader_result_same_findings_passes_through_run_validator(run):
    assert run(LEADER, leader_result=ok(canonical(LEADER))) is True


def test_nondet_functions_are_picklable_and_the_leader_result_is_calldata_safe(world):
    from genlayer import calldata
    cid = world.full_case(LEADER)
    world.resolve(cid)                                                # check_pickling=True is set by the fixture
    stored = world.vm._captured_validators[-1][0]
    assert calldata.decode(calldata.encode(stored)) == stored
    assert set(stored) == {"status", "findings"}


def test_nothing_is_persisted_by_validator_runs(world):
    cid = world.full_case(LEADER)
    world.resolve(cid)
    before = world.case(cid)
    world.mock(H.reply_for({"SPAM": H.NOT, "HARASSMENT": H.NOT}))
    world.vm.run_validator()
    assert world.case(cid) == before
