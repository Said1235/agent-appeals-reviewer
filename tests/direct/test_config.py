"""Deployment, configuration, access control, policy model (requirements R1, R2; tests 1-14, 33)."""
import json

import pytest
import helpers as H


def test_zero_argument_deployment_and_initial_state(bare):
    cfg = bare.c.get_configuration()
    assert cfg["owner"] == bare.owner.as_hex                      # owner == actual deployer
    assert cfg["pending_owner"] == "0x" + "00" * 20
    assert cfg["policy_configured"] is False and cfg["current_policy_version"] == 0 and cfg["current_policy_hash"] == ""
    assert cfg["appeal_window_seconds"] == 604800 and cfg["next_case_id"] == 1
    assert bare.c.get_current_policy_metadata() == {"configured": False, "version": 0, "hash": ""}


def test_unconfigured_contract_is_queryable_but_rejects_actions(bare, direct_vm):
    with bare.as_(bare.owner):
        bare.c.register_agent(bare.mod, "agent-1.0")
    with direct_vm.expect_revert("POLICY_NOT_CONFIGURED"):
        bare.record()
    with direct_vm.expect_revert("POLICY_VERSION_NOT_FOUND"):
        bare.c.get_policy_hash(1)
    with direct_vm.expect_revert("CASE_NOT_FOUND"):
        bare.c.get_case(1)


def test_publish_policy_versions_and_hash_stability(bare):
    with bare.as_(bare.owner):
        assert bare.c.publish_policy(H.pj(H.policy())) == 1
        h1 = bare.c.get_policy_hash(1)
        assert h1 == H.canon_policy_hash(H.policy())                              # independent recomputation
        reordered = H.policy(rules=list(reversed(H.RULES)))                        # rule order is not semantic
        spaced = json.dumps(reordered, indent=4, sort_keys=True)                   # whitespace / key order not semantic
        with pytest.raises(Exception, match="POLICY_UNCHANGED"):
            bare.c.publish_policy(spaced)
        changed = [dict(r) for r in H.RULES]; changed[0]["description"] += "!"      # one character changes the hash
        assert bare.c.publish_policy(H.pj(H.policy(changed))) == 2
    assert bare.c.get_policy_hash(1) == h1                                         # old version is immutable
    assert bare.c.get_policy_hash(2) != h1
    meta = bare.c.get_current_policy_metadata()
    assert meta["version"] == 2 and meta["hash"] == bare.c.get_policy_hash(2) and meta["configured"] is True


def _bad(mut):
    d = H.policy([dict(r) for r in H.RULES]); mut(d); return H.pj(d)


BAD_POLICIES = [
    ("malformed json", "{not json", "BAD_POLICY_JSON"),
    ("not an object", "[]", "BAD_POLICY_SCHEMA"),
    ("unknown top field", H.pj(H.policy(extra=1)), "BAD_POLICY_SCHEMA"),
    ("missing name", json.dumps({"schema_version": 1, "rules": H.RULES}), "BAD_POLICY_SCHEMA"),
    ("wrong schema version", _bad(lambda d: d.update(schema_version=2)), "BAD_POLICY_SCHEMA"),
    ("bool schema version", _bad(lambda d: d.update(schema_version=True)), "BAD_POLICY_SCHEMA"),
    ("empty name", _bad(lambda d: d.update(name="  ")), "BAD_POLICY_NAME"),
    ("no rules", _bad(lambda d: d.update(rules=[])), "BAD_POLICY_RULES"),
    ("too many rules", H.pj(H.policy([{**H.RULES[0], "id": f"R{i}"} for i in range(13)])), "BAD_POLICY_RULES"),
    ("duplicate rule id", _bad(lambda d: d["rules"].append(dict(d["rules"][0]))), "DUPLICATE_RULE_ID"),
    ("lowercase rule id", _bad(lambda d: d["rules"][0].update(id="spam")), "BAD_RULE_ID"),
    ("comma in rule id", _bad(lambda d: d["rules"][0].update(id="A,B")), "BAD_RULE_ID"),
    ("33-char rule id", _bad(lambda d: d["rules"][0].update(id="A" * 33)), "BAD_RULE_ID"),
    ("empty description", _bad(lambda d: d["rules"][0].update(description="")), "BAD_RULE_DESCRIPTION"),
    ("empty criteria", _bad(lambda d: d["rules"][0].update(violation_criteria=" ")), "BAD_RULE_CRITERIA"),
    ("rank 0", _bad(lambda d: d["rules"][0].update(max_severity=0)), "BAD_ACTION_RANK"),
    ("rank 5", _bad(lambda d: d["rules"][0].update(max_severity=5)), "BAD_ACTION_RANK"),
    ("bool rank", _bad(lambda d: d["rules"][0].update(max_severity=True)), "BAD_ACTION_RANK"),
    ("float rank", _bad(lambda d: d["rules"][0].update(max_severity=2.0)), "BAD_ACTION_RANK"),
    ("unknown rule field", _bad(lambda d: d["rules"][0].update(extra="x")), "BAD_POLICY_RULE"),
    ("lone surrogate", _bad(lambda d: d["rules"][0].update(description="\ud800 broken")), "BAD_ENCODING"),
    ("deep nesting", "[" * 200 + "]" * 200, "BAD_POLICY_JSON"),
    ("deep nesting inside object", '{"schema_version":1,"name":"n","rules":' + "[" * 50 + "]" * 50 + "}", "BAD_POLICY_JSON"),
    ("huge nesting (size first)", "[" * 5000 + "]" * 5000, "BAD_POLICY_SIZE"),
    ("duplicate json key", '{"schema_version":1,"schema_version":1,"name":"n","rules":[]}', "BAD_POLICY_JSON"),
    ("NaN constant", '{"schema_version":NaN,"name":"n","rules":[]}', "BAD_POLICY_JSON"),
    ("300 KB hostile markup", "<div>" * 60000, "BAD_POLICY_SIZE"),
]


@pytest.mark.parametrize("label,doc,code", BAD_POLICIES, ids=[b[0] for b in BAD_POLICIES])
def test_invalid_policies_are_rejected_and_change_nothing(bare, direct_vm, label, doc, code):
    with bare.as_(bare.owner), direct_vm.expect_revert(code):
        bare.c.publish_policy(doc)
    assert bare.c.get_current_policy_metadata()["configured"] is False


def test_policy_size_boundary(bare, direct_vm):
    rules = [{"id": f"R{i}", "description": "d" * 400, "violation_criteria": "c" * 600, "max_severity": 1} for i in range(12)]
    with bare.as_(bare.owner), direct_vm.expect_revert("BAD_POLICY_SIZE"):
        bare.c.publish_policy(H.pj(H.policy(rules)))            # 12 * ~1 KB > 8192 bytes
    small = [{"id": "R1", "description": "é" * 400, "violation_criteria": "ü" * 300, "max_severity": 1}]   # multibyte: 400*2 > 400 bytes
    with bare.as_(bare.owner), direct_vm.expect_revert("BAD_RULE_DESCRIPTION"):
        bare.c.publish_policy(H.pj(H.policy(small)))
    ok = [{"id": "R1", "description": "é" * 200, "violation_criteria": "ü" * 300, "max_severity": 1}]  # exactly 400 / 600 bytes
    with bare.as_(bare.owner):
        assert bare.c.publish_policy(H.pj(H.policy(ok))) == 1


def test_owner_only_operations(bare, direct_vm):
    for fn in (
        lambda: bare.c.publish_policy(H.pj(H.policy())),
        lambda: bare.c.set_appeal_window(172800),
        lambda: bare.c.register_agent(bare.mod, "agent-1.0"),
        lambda: bare.c.deregister_agent(bare.mod),
        lambda: bare.c.transfer_ownership(bare.stranger),
    ):
        with bare.as_(bare.stranger), direct_vm.expect_revert("NOT_OWNER"):
            fn()
    assert bare.c.get_configuration()["owner"] == bare.owner.as_hex and bare.c.get_configuration()["next_case_id"] == 1


def test_agent_registry(bare, direct_vm):
    with bare.as_(bare.owner):
        bare.c.register_agent(bare.mod, "agent-1.0")
        assert bare.c.is_agent(bare.mod) is True and bare.c.is_agent(bare.mod2) is False
        with direct_vm.expect_revert("ALREADY_REGISTERED"):
            bare.c.register_agent(bare.mod, "agent-1.0")
        with direct_vm.expect_revert("ZERO_ADDRESS"):
            bare.c.register_agent(bare.A(0), "agent-1.0")
        bare.c.deregister_agent(bare.mod)
        assert bare.c.is_agent(bare.mod) is False
        with direct_vm.expect_revert("NOT_AGENT"):
            bare.c.deregister_agent(bare.mod)


def test_two_step_ownership_transfer(bare, direct_vm):
    with bare.as_(bare.owner):
        with direct_vm.expect_revert("ZERO_ADDRESS"):
            bare.c.transfer_ownership(bare.A(0))
        bare.c.transfer_ownership(bare.other)
    assert bare.c.get_configuration()["owner"] == bare.owner.as_hex                  # nothing changes until accepted
    with bare.as_(bare.stranger), direct_vm.expect_revert("NOT_PENDING_OWNER"):
        bare.c.accept_ownership()
    with bare.as_(bare.other):
        bare.c.accept_ownership()
    cfg = bare.c.get_configuration()
    assert cfg["owner"] == bare.other.as_hex and cfg["pending_owner"] == "0x" + "00" * 20
    with bare.as_(bare.owner), direct_vm.expect_revert("NOT_OWNER"):                 # old owner lost every privilege
        bare.c.register_agent(bare.mod, "agent-1.0")
    with bare.as_(bare.other), direct_vm.expect_revert("NOT_PENDING_OWNER"):         # cannot accept twice
        bare.c.accept_ownership()


@pytest.mark.parametrize("seconds,ok", [(86399, False), (86400, True), (31536000, True), (31536001, False), (0, False), (-5, False)])
def test_appeal_window_bounds(bare, direct_vm, seconds, ok):
    with bare.as_(bare.owner):
        if ok:
            bare.c.set_appeal_window(seconds)
            assert bare.c.get_configuration()["appeal_window_seconds"] == seconds
        else:
            with direct_vm.expect_revert("BAD_APPEAL_WINDOW"):
                bare.c.set_appeal_window(seconds)


def test_limits_view_matches_the_documented_bounds(bare):
    lim = bare.c.get_limits()
    assert lim["max_policy_bytes"] == 8192 and lim["max_alleged_rules"] == 5 and lim["max_evidence_items"] == 5
