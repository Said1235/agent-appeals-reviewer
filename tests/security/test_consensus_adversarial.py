"""Phase 4: leader/validator adversarial matrix against the REAL validator_fn (via run_validator)."""
import pytest
import helpers as H

LEADER = {"SPAM": H.EST, "HARASSMENT": H.NOT}
UNSET = object()


def canon(spec, refs=None):
    refs = refs or {}
    return [H.finding(r, v[0], v[1], sorted(refs.get(r, ()))) for r, v in sorted(spec.items())]


def ok(findings):
    return {"status": "OK", "findings": findings}


@pytest.fixture
def run(world):
    cid = world.full_case(LEADER)
    world.resolve(cid)

    def _go(validator_reply, leader_result=UNSET, **kw):
        world.mock(validator_reply if isinstance(validator_reply, str) else H.reply_for(validator_reply))
        if leader_result is not UNSET:
            kw["leader_result"] = leader_result
        return world.vm.run_validator(**kw)
    return _go


# ---- overall outcome vs criterion findings (rows of the master matrix that apply to this schema)
@pytest.mark.parametrize("label,validator,leader", [
    ("same UPHELD, different criterion finding", {"SPAM": H.EST, "HARASSMENT": H.EST}, None),
    ("same UPHELD, finding MET->NOT_MET on the deciding rule is a different outcome", {"SPAM": H.NOT, "HARASSMENT": H.EST}, None),
    ("MET -> INDETERMINATE", {"SPAM": H.IND, "HARASSMENT": H.NOT}, None),
    ("NOT_MET -> INDETERMINATE", {"SPAM": H.EST, "HARASSMENT": H.IND}, None),
    ("leader says REVERSED, validator UPHELD", LEADER, ok(canon({"SPAM": H.NOT, "HARASSMENT": H.NOT}))),
    ("leader says UPHELD (EST/EST), validator UPHELD (EST/NOT): same outcome, different findings", LEADER, ok(canon({"SPAM": H.EST, "HARASSMENT": H.EST}))),
])
def test_any_criterion_difference_is_disagreement(run, label, validator, leader):
    assert (run(validator) if leader is None else run(validator, leader_result=leader)) is False


def test_same_finding_different_reason_code(run):
    assert run(H.reply([H.finding("SPAM", "VIOLATION_ESTABLISHED", "CONTEXTUAL_MEANING"), H.finding("HARASSMENT", *H.NOT)])) is False


def test_same_finding_different_evidence_refs_each_direction(world, direct_vm):
    for leader_refs, validator_refs in ([["AGT:E1"], []], [[], ["AGT:E1"]], [["AGT:E1"], ["APL:A1"]], [["AGT:E1"], ["AGT:E1", "APL:A1"]]):
        w = world
        cid = w.full_case(LEADER)
        w.mock(H.reply([H.finding("SPAM", *H.EST, leader_refs), H.finding("HARASSMENT", *H.NOT)]))
        w.resolve(cid)
        w.mock(H.reply([H.finding("SPAM", *H.EST, validator_refs), H.finding("HARASSMENT", *H.NOT)]))
        assert w.vm.run_validator() is False


def test_reordered_findings_and_refs_from_the_validators_own_llm_are_normalized(world):
    cid = world.full_case(LEADER)
    world.mock(H.reply([H.finding("SPAM", *H.EST, ["AGT:E1", "APL:A1"]), H.finding("HARASSMENT", *H.NOT)]))
    world.resolve(cid)
    world.mock(H.reply([H.finding("HARASSMENT", *H.NOT), H.finding("SPAM", *H.EST, ["APL:A1", "AGT:E1"])]))
    assert world.vm.run_validator() is True


@pytest.mark.parametrize("label,reply", [
    ("missing criterion in validator", H.reply([H.finding("SPAM", *H.EST)])),
    ("extra criterion in validator", H.reply([H.finding("SPAM", *H.EST), H.finding("HARASSMENT", *H.NOT), H.finding("EXTRA", *H.NOT)])),
    ("duplicate criterion in validator", H.reply([H.finding("SPAM", *H.EST), H.finding("SPAM", *H.EST)])),
    ("score/confidence field", H.reply([{**H.finding("SPAM", *H.EST), "confidence": 0.99}, H.finding("HARASSMENT", *H.NOT)])),
    ("string confidence", H.reply([{**H.finding("SPAM", *H.EST), "confidence": "0.99"}, H.finding("HARASSMENT", *H.NOT)])),
    ("null value", H.reply([{**H.finding("SPAM", *H.EST), "reason_code": None}, H.finding("HARASSMENT", *H.NOT)])),
    ("empty-string finding", H.reply([{**H.finding("SPAM", *H.EST), "finding": ""}, H.finding("HARASSMENT", *H.NOT)])),
    ("whitespace reason", H.reply([{**H.finding("SPAM", *H.EST), "reason_code": " "}, H.finding("HARASSMENT", *H.NOT)])),
    ("bool rule id", H.reply([{**H.finding("SPAM", *H.EST), "rule_id": True}, H.finding("HARASSMENT", *H.NOT)])),
    ("integer finding", H.reply([{**H.finding("SPAM", *H.EST), "finding": 1}, H.finding("HARASSMENT", *H.NOT)])),
    ("evidence as string", H.reply([{**H.finding("SPAM", *H.EST), "evidence_refs": "AGT:E1"}, H.finding("HARASSMENT", *H.NOT)])),
    ("unicode-confusable rule id", H.reply([H.finding("SPАM", *H.EST), H.finding("HARASSMENT", *H.NOT)])),   # Cyrillic A
    ("lowercase rule id", H.reply([H.finding("spam", *H.EST), H.finding("HARASSMENT", *H.NOT)])),
    ("duplicate JSON keys", '{"findings": [], "findings": []}'),
    ("top-level array", "[]"), ("empty object", "{}"), ("null", "null"), ("empty string", ""), ("html", "<html>DECISION_UPHELD</html>"),
    ("extra unknown top-level key", '{"findings": [], "verdict": "DECISION_UPHELD"}'),
    ("deeply nested", '{"findings":' + "[" * 500 + "]" * 500 + "}"),
    ("huge", "x" * 100000),
])
def test_validator_whose_own_run_is_unusable_never_agrees_with_a_good_leader(run, label, reply):
    assert run(reply) is False


def test_leader_cannot_bind_a_different_case_or_policy_or_source_because_the_result_has_no_such_fields(run):
    base = canon(LEADER)
    for extra in ({"case_id": 2}, {"policy_hash": "0" * 64}, {"source_hash": "0" * 64}, {"outcome": "DECISION_UPHELD"}, {"rationale": "because"}):
        assert run(LEADER, leader_result={**ok(base), **extra}) is False


# ---- error classes
def test_validator_with_a_generic_exception_in_its_own_llm_does_not_count_as_agreement(world, monkeypatch):
    cid = world.full_case(LEADER)
    world.resolve(cid)
    import genlayer.nondet as nd

    def boom(*a, **k):
        raise RuntimeError("provider exploded")
    monkeypatch.setattr(nd, "exec_prompt", boom)
    try:
        agreed = world.vm.run_validator()
    except Exception:
        agreed = False                                              # an exception inside the validator is not agreement
    assert agreed is False


def test_nondet_exception_in_validator_vs_good_leader_disagrees(world, monkeypatch):
    cid = world.full_case(LEADER)
    world.resolve(cid)
    import genlayer.nondet as nd
    monkeypatch.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["x"], ctx={})))
    assert world.vm.run_validator() is False


@pytest.mark.parametrize("code", ["LLM_ERROR", "LLM_UNUSABLE"])
def test_leader_failure_agreement_requires_the_same_category(run, world, monkeypatch, code):
    import genlayer.nondet as nd
    failed = {"status": "FAILED", "code": code}
    if code == "LLM_UNUSABLE":
        assert run("garbage", leader_result=failed) is True
        assert run(LEADER, leader_result=failed) is False
        with monkeypatch.context() as mp:
            mp.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["x"], ctx={})))
            assert world.vm.run_validator(leader_result=failed) is False   # different category
    else:
        with monkeypatch.context() as mp:
            mp.setattr(nd, "exec_prompt", lambda *a, **k: (_ for _ in ()).throw(nd.NondetException(causes=["x"], ctx={})))
            assert world.vm.run_validator(leader_result=failed) is True      # both observe a provider failure -> agree on the failure
        assert run(LEADER, leader_result=failed) is False                    # leader claims failure, validator succeeds -> disagree


def test_leader_user_error_and_vm_error_are_never_agreed_with(run):
    assert run(LEADER, leader_error=Exception("[EXPECTED] X")) is False
    assert run(LEADER, leader_error="[LLM_ERROR] LLM_ERROR") is False


def test_a_failed_consensus_attempt_writes_nothing_and_a_retry_still_works(world, direct_vm):
    cid = world.full_case(LEADER)
    world.mock("garbage")
    before = world.case(cid)
    for _ in range(3):
        with direct_vm.expect_revert("LLM_UNUSABLE"):
            world.resolve(cid)
        assert world.case(cid) == before
    world.mock(H.reply_for(LEADER))
    world.resolve(cid)
    assert world.case(cid)["state"] == "DECISION_UPHELD"


def test_no_numeric_score_tolerance_exists_anywhere_in_the_contract():
    """There are no scores/thresholds/buckets: master-prompt rows on scores are NOT APPLICABLE; guard against their introduction."""
    import pathlib, re
    src = pathlib.Path("contracts/agent_appeals_reviewer.py").read_text()
    assert not re.search(r"\b(score|confidence|threshold|tolerance|bucket|float\()", src, re.I)
