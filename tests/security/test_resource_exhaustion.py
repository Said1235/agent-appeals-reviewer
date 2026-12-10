"""Phase 9: bounded, controlled rejection of pathological input; no crash class other than UserError; no storage growth on failure."""
import json
import time

import pytest
import helpers as H


def expect_user_error(world, fn):
    from genlayer.vm import UserError
    with pytest.raises(UserError) as e:
        fn()
    assert str(e.value).startswith("UserError('[EXPECTED] ") or "[EXPECTED]" in str(e.value)
    return str(e.value)


def rules_with(**kw):
    return [{**H.RULES[0], **kw}] + H.RULES[1:]


@pytest.mark.parametrize("label,doc", [
    ("4000-digit integer rank", '{"schema_version":1,"name":"n","rules":[{"id":"A","description":"d","violation_criteria":"c","max_severity":' + "9" * 4000 + "}]}"),
    ("5000-digit integer (parser limit)", '{"schema_version":1,"name":"n","rules":[{"id":"A","description":"d","violation_criteria":"c","max_severity":' + "9" * 5000 + "}]}"),
    ("exponent float", '{"schema_version":1e0,"name":"n","rules":[]}'),
    ("negative zero", '{"schema_version":-0,"name":"n","rules":[]}'),
    ("unicode escapes everywhere", '{"schema_version":1,"name":"' + "\\u0041" * 1500 + '","rules":[]}'),
    ("nested but inside a string", json.dumps({"schema_version": 1, "name": "[" * 60, "rules": []})),
    ("backslash storm", '{"schema_version":1,"name":"' + "\\\\" * 3000 + '","rules":[]}'),
    ("quote storm", '{"schema_version":1,"name":"' + '\\"' * 3000 + '","rules":[]}'),
    ("only whitespace", " " * 8000), ("NUL bytes", "\x00" * 100), ("BOM", "\ufeff{}"),
])
def test_pathological_policy_text_yields_a_controlled_user_error(bare, label, doc):
    with bare.as_(bare.owner):
        expect_user_error(bare, lambda: bare.c.publish_policy(doc))
    assert bare.c.get_current_policy_metadata()["configured"] is False


@pytest.mark.parametrize("depth,ok", [(1, True), (3, True), (4, False), (6, False)])
def test_json_depth_boundary_is_exact(bare, depth, ok):
    """root object = depth 1, so up to 3 more nesting levels are within MAX_JSON_DEPTH=4; deeper must be refused, never crash."""
    nest = "[" * depth + "]" * depth
    doc = '{"items":[],"x":' + nest + "}"
    from genlayer.vm import UserError
    with pytest.raises(UserError):
        bare.module._validate_evidence(doc)                          # unknown field either way, but depth is checked FIRST
    code = None
    try:
        bare.module._validate_evidence(doc)
    except UserError as e:
        code = str(e)
    assert ("BAD_EVIDENCE_JSON" in code) == (not ok)


def test_valid_text_with_many_brackets_quotes_and_backslashes_is_not_falsely_rejected(world):
    nasty = "[[[[[[[[[[ {{{{{{ \\\\ \\\" ]]]] }}}} " * 20
    cid = world.record(content=nasty[:3000], evidence_json=H.ev(("E1", "[[[[[", nasty[:1000])), rationale=nasty[:900])
    assert cid == 1
    pol = H.pj(H.policy([{**H.RULES[0], "description": nasty[:390], "violation_criteria": nasty[:590]}] + H.RULES[1:]))
    with world.as_(world.owner):
        assert world.c.publish_policy(pol) == 2


def test_failed_calls_never_grow_state(world, direct_vm):
    base = (world.c.get_configuration(), world.c.get_current_policy_metadata())
    for i in range(60):
        for bad in (dict(content=""), dict(rule_ids=["NOPE"]), dict(severity=9), dict(evidence_json="{"), dict(policy_json="x" * 9000)):
            with pytest.raises(Exception):
                world.record(**bad)
    assert (world.c.get_configuration(), world.c.get_current_policy_metadata()) == base


def test_many_cases_do_not_slow_exact_lookup(world):
    for _ in range(60):
        world.record()
    t = time.time()
    for i in (1, 30, 60):
        world.case(i)
    assert time.time() - t < 2.0


def test_every_operation_on_maximum_input_stays_fast_in_direct_mode(world):
    q = '"'
    pol = H.pj(H.policy([{"id": f"R{i:02d}", "description": q * 200, "violation_criteria": q * 100, "max_severity": 4} for i in range(10)]))
    me = H.ev(*[(f"E{i}", "d", f"{i}" + q * 740) for i in range(5)])
    ae = H.ev(*[(f"A{i}", "d", f"{i}" + q * 740) for i in range(5)])
    ids = [f"R{i:02d}" for i in range(5)]
    kw = dict(content=q * 3000, context=q * 3000, rationale=q * 1000)
    t = time.time()
    with world.as_(world.owner):
        world.c.publish_policy(pol)
    cid = world.record(policy_json=pol, rule_ids=ids, evidence_json=me, severity=4, **kw)
    world.appeal(cid, statement=q * 2000, evidence=ae)
    world.mock(H.reply([H.finding(r, *H.NOT) for r in ids]))
    world.resolve(cid, policy_json=pol, agent_evidence_json=me, appeal_statement=q * 2000, appeal_evidence_json=ae, **kw)
    assert time.time() - t < 10.0 and world.case(cid)["state"] == "DECISION_REVERSED"


@pytest.mark.parametrize("n,ok", [(5, True), (6, False)])
def test_alleged_rule_and_evidence_count_boundaries(world, direct_vm, n, ok):
    rules = [{"id": f"R{i}", "description": "d", "violation_criteria": "c", "max_severity": 4} for i in range(8)]
    pol = H.pj(H.policy(rules))
    with world.as_(world.owner):
        world.c.publish_policy(pol)
    ids = [f"R{i}" for i in range(n)]
    if ok:
        world.record(policy_json=pol, rule_ids=ids)
    else:
        with direct_vm.expect_revert("BAD_RULE_IDS"):
            world.record(policy_json=pol, rule_ids=ids)
