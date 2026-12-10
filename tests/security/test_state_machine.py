"""Phase 5: every state x every public operation x relevant caller, against an INDEPENDENT transition table."""
import pytest
import helpers as H
from test_cases import _iso

STATES = ["DECISION_RECORDED", "APPEAL_SUBMITTED", "DECISION_UPHELD", "DECISION_REVERSED", "DECISION_MODIFIED", "APPEAL_INDETERMINATE", "UNAPPEALED_CLOSED"]
RESOLVE_SPEC = {
    "DECISION_UPHELD": {"SPAM": H.EST, "HARASSMENT": H.NOT},
    "DECISION_REVERSED": {"SPAM": H.NOT, "HARASSMENT": H.NOT},
    "APPEAL_INDETERMINATE": {"SPAM": H.NOT, "HARASSMENT": H.IND},
}


def make_case_in_state(world, state):
    cid = world.record()
    if state == "DECISION_RECORDED":
        return cid
    if state == "UNAPPEALED_CLOSED":
        world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 1))
        with world.as_(world.stranger):
            world.c.close_unappealed_case(cid)
        return cid
    world.appeal(cid)
    if state == "APPEAL_SUBMITTED":
        return cid
    if state == "DECISION_MODIFIED":
        return None                                           # needs a dedicated policy; covered in test_modified_state below
    world.mock(H.reply_for(RESOLVE_SPEC[state]))
    world.resolve(cid)
    assert world.case(cid)["state"] == state
    return cid


# (state, operation) -> expected error code, or None for success
TABLE = {
    "DECISION_RECORDED":      {"appeal": None, "resolve": "NOT_APPEALED", "close_early": "APPEAL_WINDOW_OPEN"},
    "APPEAL_SUBMITTED":     {"appeal": "APPEAL_ALREADY_SUBMITTED", "resolve": None, "close_early": "INVALID_STATE"},
    "DECISION_UPHELD":        {"appeal": "INVALID_STATE", "resolve": "INVALID_STATE", "close_early": "INVALID_STATE"},
    "DECISION_REVERSED":      {"appeal": "INVALID_STATE", "resolve": "INVALID_STATE", "close_early": "INVALID_STATE"},
    "APPEAL_INDETERMINATE": {"appeal": "INVALID_STATE", "resolve": "INVALID_STATE", "close_early": "INVALID_STATE"},
    "UNAPPEALED_CLOSED":    {"appeal": "INVALID_STATE", "resolve": "INVALID_STATE", "close_early": "INVALID_STATE"},
}


@pytest.mark.parametrize("state", list(TABLE))
@pytest.mark.parametrize("op", ["appeal", "resolve", "close_early"])
def test_transition_table(world, direct_vm, state, op):
    cid = make_case_in_state(world, state)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    before = world.case(cid)
    expected = TABLE[state][op]
    other_cases_before = None

    def run():
        if op == "appeal":
            world.appeal(cid)
        elif op == "resolve":
            world.resolve(cid)
        else:
            with world.as_(world.stranger):
                world.c.close_unappealed_case(cid)

    if expected is None:
        run()
        assert world.case(cid) != before
    else:
        with direct_vm.expect_revert(expected):
            run()
        assert world.case(cid) == before                                       # a rejected transition mutates nothing


def test_modified_state_is_terminal_too(world, direct_vm):
    rules = [{**H.RULES[0], "max_severity": 1}, {**H.RULES[1], "max_severity": 3}] + H.RULES[2:]
    with world.as_(world.owner):
        world.c.publish_policy(H.pj(H.policy(rules)))
    pj = H.pj(H.policy(rules))
    cid = world.record(policy_json=pj)
    world.appeal(cid)
    world.mock(H.reply_for({"SPAM": H.EST, "HARASSMENT": H.NOT}))
    world.resolve(cid, policy_json=pj)
    assert world.case(cid)["state"] == "DECISION_MODIFIED"
    before = world.case(cid)
    for fn in (lambda: world.appeal(cid), lambda: world.resolve(cid, policy_json=pj)):
        with direct_vm.expect_revert("INVALID_STATE"):
            fn()
    with direct_vm.expect_revert("INVALID_STATE"), world.as_(world.stranger):
        world.c.close_unappealed_case(cid)
    assert world.case(cid) == before


def test_closing_after_deadline_only_from_recorded(world, direct_vm):
    cid = world.record()
    world.appeal(cid)
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 10 ** 6))
    with direct_vm.expect_revert("INVALID_STATE"), world.as_(world.stranger):
        world.c.close_unappealed_case(cid)                                       # an appeal pending past the deadline is NOT closable


def test_resolution_has_no_time_limit_and_is_not_blocked_by_deadline(world):
    cid = world.full_case()
    world.vm.warp(_iso(world.case(cid)["appeal_deadline"] + 10 ** 7))
    world.resolve(cid)
    assert world.case(cid)["state"] == "DECISION_UPHELD"


def test_resolution_time_is_recorded_from_transaction_time_not_host_clock(world):
    cid = world.full_case()
    world.vm.warp("2027-03-04T05:06:07Z")
    world.resolve(cid)
    assert world.case(cid)["resolved_at"] == 1803100367 - 0 or world.case(cid)["resolved_at"] > 1796083200
    import datetime
    assert world.case(cid)["resolved_at"] == int(datetime.datetime(2027, 3, 4, 5, 6, 7, tzinfo=datetime.timezone.utc).timestamp())


@pytest.mark.parametrize("window", [86400, 31536000])
def test_deadline_arithmetic_at_both_window_extremes(world, direct_vm, window):
    with world.as_(world.owner):
        world.c.set_appeal_window(window)
    cid = world.record()
    d = world.case(cid)["appeal_deadline"]
    assert d - world.case(cid)["created_at"] == window
    world.vm.warp(_iso(d)); world.appeal(cid)                                     # inclusive
    cid2 = world.record()
    world.vm.warp(_iso(world.case(cid2)["appeal_deadline"] + 1))
    with direct_vm.expect_revert("APPEAL_WINDOW_CLOSED"):
        world.appeal(cid2)


def test_repeated_calls_in_the_same_transaction_second_are_consistent(world, direct_vm):
    cid = world.record()
    world.appeal(cid)
    with direct_vm.expect_revert("APPEAL_ALREADY_SUBMITTED"):
        world.appeal(cid)
    world.mock(H.reply_for(RESOLVE_SPEC["DECISION_UPHELD"]))
    world.resolve(cid)
    with direct_vm.expect_revert("INVALID_STATE"):
        world.resolve(cid)


def test_idempotency_of_configuration_calls(world, direct_vm):
    with world.as_(world.owner):
        with direct_vm.expect_revert("ALREADY_REGISTERED"):
            world.c.register_agent(world.mod, "agent-1.0")
        world.c.deregister_agent(world.mod)
        with direct_vm.expect_revert("NOT_AGENT"):
            world.c.deregister_agent(world.mod)
        with direct_vm.expect_revert("POLICY_UNCHANGED"):
            world.c.publish_policy(H.pj(H.policy()))
    assert world.c.get_current_policy_metadata()["version"] == 1


def test_case_identity_exact_lookup_and_no_wallet_history_inference(world, direct_vm):
    ids = [world.record() for _ in range(3)] + [world.record(subject=world.other) for _ in range(2)]
    assert ids == [1, 2, 3, 4, 5]
    for i in ids:
        assert world.case(i)["case_id"] == i
    assert [world.case(i)["subject"] for i in ids] == [world.subject.as_hex] * 3 + [world.other.as_hex] * 2
    for bad in (0, 6, -1, 2 ** 70):
        with direct_vm.expect_revert("CASE_NOT_FOUND"):
            world.case(bad)
