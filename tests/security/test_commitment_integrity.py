"""Phase 6.2 / 6.3: every commitment input is bound; encoding is unambiguous; cross-instance behaviour."""
import unicodedata

import pytest
import helpers as H

BASE = dict(contract_hex="0xC", case_id=1, subject_hex="0xS", agent_hex="0xM", agent_version="v1", policy_hash="p" * 64, severity=2, rule_ids_csv="A,B", reason_code="R",
            content="content", context="ctx", rationale="why", agent_evidence_canon='{"items":[]}')


@pytest.mark.parametrize("field,new", [
    ("contract_hex", "0xD"), ("case_id", 2), ("subject_hex", "0xT"), ("agent_hex", "0xN"), ("agent_version", "v2"), ("policy_hash", "q" * 64), ("severity", 3),
    ("rule_ids_csv", "A,C"), ("reason_code", "S"), ("content", "content "), ("context", ""), ("rationale", "why!"), ("agent_evidence_canon", '{"items":[1]}'),
])
def test_every_decision_commitment_input_is_bound(world, field, new):
    f = world.module._decision_commitment
    assert f(**BASE) != f(**{**BASE, field: new})
    assert f(**BASE) == f(**dict(BASE))                       # deterministic


def test_appeal_commitment_binds_case_action_statement_and_evidence(world):
    f = world.module._appeal_commitment
    base = f("0xC", 1, "a" * 64, "stmt", "{}")
    assert len({base, f("0xD", 1, "a" * 64, "stmt", "{}"), f("0xC", 2, "a" * 64, "stmt", "{}"), f("0xC", 1, "b" * 64, "stmt", "{}"), f("0xC", 1, "a" * 64, "stmt2", "{}"), f("0xC", 1, "a" * 64, "stmt", "{ }")}) == 6


def test_encoding_is_unambiguous_across_field_boundaries(world):
    c = world.module._commit
    assert c("D", ["ab", "c"]) != c("D", ["a", "bc"])
    assert c("D", ["", "x"]) != c("D", ["x", ""])
    assert c("D", ["x"]) != c("D", ["x", ""])                  # absent vs empty
    assert c("D", ["a\x00b"]) != c("D", ["a", "b"])
    assert c("D1", ["x"]) != c("D2", ["x"])                    # domain separation
    assert c("AR1/decision", ["x"]) != c("AR1/appeal", ["x"])


def test_matches_independent_implementation_on_awkward_text(world):
    for s in ["", " ", "é", "日本語", "\u202e", "a\r\nb", "\U0001F600", "x" * 5000]:
        assert world.module._commit("D", [s, s]) == H.commit("D", [s, s])


@pytest.mark.parametrize("a,b", [
    ("caf\u00e9", unicodedata.normalize("NFD", "caf\u00e9")),   # NFC vs NFD
    ("line1\nline2", "line1\r\nline2"),                          # LF vs CRLF
    ("text", "text "), ("text", " text"), ("text", "te\u200bxt"), ("a", "\u0430"),   # whitespace, zero-width, Cyrillic confusable
])
def test_text_commitments_are_byte_exact_so_lookalikes_never_collide(world, a, b):
    ca, cb = world.record(content=a), world.record(content=b)
    assert world.case(ca)["decision_commitment"] != world.case(cb)["decision_commitment"]


def test_dropping_or_adding_a_rule_id_changes_the_commitment_inputs(world):
    one, two = world.record(rule_ids=["SPAM"]), world.record(rule_ids=["SPAM", "HARASSMENT"])
    assert world.case(one)["rule_ids"] != world.case(two)["rule_ids"]


def test_commitments_are_bound_to_this_contract_instance(world, monkeypatch):
    """Wiring test (Direct Mode cannot re-address a deployed contract): the commitment must change with the instance identity.
    The real-executor scenario (tools/real_engine/audit_check.py, 'two instances') proves the identity differs between real instances."""
    cid = world.record()
    first = world.case(cid)["decision_commitment"]
    independent = H.commit("AR1/decision", [world.addr, "1", world.subject.as_hex, world.mod.as_hex, "agent-1.0", H.canon_policy_hash(H.policy()), "2", "HARASSMENT,SPAM", "PROMO",
                                          "Buy my coins now!!! Buy my coins now!!!", "Thread about gardening.", "Repeated promotion in a gardening thread.",
                                          H.canon_evidence([("E1", "earlier post", "Buy my coins, best price")])])
    assert first == independent and world.addr.lower().startswith("0x")
    snap = world.vm.snapshot()
    world.vm.revert(snap)
    monkeypatch.setattr(world.module, "_self_hex", lambda: "0x" + "99" * 20)
    cid2 = world.record()
    assert world.case(cid2)["decision_commitment"] != first, "AUDIT: commitments do not depend on the contract instance"
