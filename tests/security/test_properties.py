"""Phase 13.1: property-based tests (hypothesis) against independent oracles."""
import itertools
import json

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
import helpers as H

S = dict(max_examples=400, deadline=None, suppress_health_check=list(HealthCheck))
EST, NOT, IND = "VIOLATION_ESTABLISHED", "VIOLATION_NOT_ESTABLISHED", "INDETERMINATE"


from helpers import oracle  # noqa: E402


@st.composite
def scenario(draw):
    n = draw(st.integers(1, 5))
    ids = [f"R{i}" for i in range(n)]
    findings = {r: draw(st.sampled_from([EST, NOT, IND])) for r in ids}
    caps = {r: draw(st.integers(1, 4)) for r in ids}
    return findings, draw(st.integers(1, 4)), caps


@settings(**S)
@given(scenario())
def test_outcome_function_equals_the_completion_oracle(world, sc):
    findings, rank, caps = sc
    fl = [H.finding(r, f, {EST: "DIRECT_TEXT_MATCH", NOT: "NO_POLICY_MATCH", IND: "INSUFFICIENT_CONTEXT"}[f]) for r, f in findings.items()]
    assert world.module._derive_outcome(fl, rank, caps) == oracle(findings, rank, caps)


@settings(**S)
@given(scenario())
def test_outcome_is_independent_of_finding_order_and_never_invents_rank(world, sc):
    findings, rank, caps = sc
    code = {EST: "DIRECT_TEXT_MATCH", NOT: "NO_POLICY_MATCH", IND: "INSUFFICIENT_CONTEXT"}
    fl = [H.finding(r, f, code[f]) for r, f in findings.items()]
    a = world.module._derive_outcome(fl, rank, caps)
    assert a == world.module._derive_outcome(list(reversed(fl)), rank, caps)
    out, r = a
    assert (r == 0) == (out in ("DECISION_REVERSED", "INDETERMINATE")) and r <= max(rank, 4)
    if out == "DECISION_MODIFIED":
        assert r < rank
    if out == "DECISION_UPHELD":
        assert r == rank


@settings(**S)
@given(st.lists(st.text(max_size=12), max_size=5), st.lists(st.text(max_size=12), max_size=5))
def test_commitment_encoding_is_injective_on_field_lists(world, a, b):
    ca, cb = world.module._commit("D", a), world.module._commit("D", b)
    assert (ca == cb) == (a == b)
    assert ca == H.commit("D", a)


TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60)


@settings(**S)
@given(st.lists(st.tuples(st.text(alphabet="ABCDEFGHIJ", min_size=1, max_size=4), TEXT.filter(lambda t: t.strip() != ""), TEXT.filter(lambda t: t.strip() != ""), st.integers(1, 4)), min_size=1, max_size=6, unique_by=lambda t: t[0]), st.randoms())
def test_policy_hash_is_invariant_to_layout_and_sensitive_to_every_field(world, rules, rnd):
    mk = lambda rs: {"schema_version": 1, "name": "N", "rules": [{"id": i, "description": d or "d", "violation_criteria": c or "c", "max_severity": k} for i, d, c, k in rs]}
    doc = mk(rules)
    shuffled = list(doc["rules"]); rnd.shuffle(shuffled)
    h1 = world.module._validate_policy(json.dumps(doc))[2]
    h2 = world.module._validate_policy(json.dumps({**doc, "rules": shuffled}, indent=3, sort_keys=True))[2]
    assert h1 == h2 == H.canon_policy_hash(doc)
    mutated = json.loads(json.dumps(doc)); mutated["rules"][0]["max_severity"] = mutated["rules"][0]["max_severity"] % 4 + 1
    assert world.module._validate_policy(json.dumps(mutated))[2] != h1


@settings(**S)
@given(st.text(max_size=300))
def test_validators_are_total_over_arbitrary_text(world, text):
    from genlayer.vm import UserError
    for fn in (world.module._validate_policy, world.module._validate_evidence):
        try:
            fn(text)
        except UserError as e:
            assert str(e).startswith("UserError('[EXPECTED] ") or "[EXPECTED]" in str(e)


JSONISH = st.recursive(st.none() | st.booleans() | st.integers(-5, 5) | st.text(max_size=8), lambda c: st.lists(c, max_size=4) | st.dictionaries(st.text(max_size=8), c, max_size=4), max_leaves=12)


@settings(**S)
@given(JSONISH)
def test_validators_are_total_over_arbitrary_json(world, obj):
    from genlayer.vm import UserError
    for fn in (world.module._validate_policy, world.module._validate_evidence):
        try:
            fn(json.dumps(obj))
        except UserError:
            pass


@settings(**S)
@given(st.lists(st.tuples(st.text(alphabet="abcXYZ09_-", min_size=1, max_size=5), TEXT.filter(lambda t: t.strip() != ""), TEXT.filter(lambda t: t.strip() != "")), max_size=5, unique_by=lambda t: t[0]), st.randoms())
def test_evidence_canonicalization_is_order_invariant_and_content_exact(world, items, rnd):
    from genlayer.vm import UserError
    doc = {"items": [{"id": i, "description": d[:100], "content": c[:200]} for i, d, c in items]}
    shuffled = {"items": rnd.sample(doc["items"], len(doc["items"]))}
    try:
        a = world.module._validate_evidence(json.dumps(doc))
    except UserError:
        with pytest.raises(UserError):
            world.module._validate_evidence(json.dumps(shuffled))
        return
    assert a[1] == world.module._validate_evidence(json.dumps(shuffled, indent=2))[1]
    assert a[1] == H.canon_evidence([(i["id"], i["description"], i["content"]) for i in doc["items"]])
