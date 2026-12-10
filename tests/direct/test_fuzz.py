"""Seeded fuzzing of the decision-bearing parsers: they must NEVER raise and must only accept the exact canonical shape."""
import json
import random

import helpers as H

RULES = ["HARASSMENT", "SPAM"]
REFS = ["AGT:E1", "APL:A1"]
ATOMS = [None, True, False, 0, 1, -1, 2.5, "", "x", "SPAM", "HARASSMENT", "OK", "FAILED", "VIOLATION_ESTABLISHED", "NO_POLICY_MATCH",
         "AGT:E1", "LLM_ERROR", [], {}, ["AGT:E1"], ["AGT:E1", "AGT:E1"], [[]], {"a": 1}, "\ud800", 10**30]


def rnd(rng, depth=0):
    if depth > 3 or rng.random() < 0.45:
        return rng.choice(ATOMS)
    if rng.random() < 0.5:
        return [rnd(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    keys = ["status", "findings", "code", "rule_id", "finding", "reason_code", "evidence_refs", "verdict"]
    return {rng.choice(keys): rnd(rng, depth + 1) for _ in range(rng.randint(0, 5))}


def test_check_result_never_raises_and_only_accepts_canonical_shapes(world):
    m = world.module
    rng = random.Random(20261201)
    accepted = 0
    for _ in range(20000):
        obj = rnd(rng)
        out = m._check_result(obj, RULES, REFS)
        if out is not None:
            accepted += 1
            if out[0] == "OK":
                assert obj == {"status": "OK", "findings": out[1]}                       # exactly what would be stored
                assert [f["rule_id"] for f in out[1]] == RULES
    assert accepted >= 0


def test_structured_mutations_of_a_valid_result_are_rejected(world):
    m = world.module
    rng = random.Random(7)
    good = {"status": "OK", "findings": [H.finding("HARASSMENT", *H.NOT), H.finding("SPAM", *H.EST, ["AGT:E1", "APL:A1"])]}
    assert m._check_result(good, RULES, REFS) == ("OK", good["findings"])
    rejected = 0
    for _ in range(3000):
        bad = json.loads(json.dumps(good))
        f = rng.choice(bad["findings"])
        op = rng.randrange(6)
        if op == 0: f[rng.choice(list(f))] = rng.choice([None, 1, [], {}, "NOPE"])
        elif op == 1: f["extra"] = rng.choice(ATOMS[:12])
        elif op == 2: del f[rng.choice(list(f))]
        elif op == 3: bad["findings"].append(rng.choice(bad["findings"]))
        elif op == 4: bad["findings"].pop()
        else: bad["extra"] = 1
        out = m._check_result(bad, RULES, REFS)
        if out is not None:                                                  # a mutation may land on another VALID result (e.g. refs -> []):
            assert bad == {"status": "OK", "findings": out[1]}               # then it must already be exactly canonical, never "repaired"
            rejected -= 1
        rejected += 1
    assert rejected > 2500                                                   # the overwhelming majority of mutations is rejected


def test_llm_reply_parser_never_raises_on_arbitrary_text(world, monkeypatch):
    import genlayer.nondet as nd
    m = world.module
    rng = random.Random(99)
    alphabet = list('{}[]":,\\ \n`jsonfindings_rule_idSPAM01') + ["\ud83d", "é", "```json", '"findings"', "NaN", "Infinity"]
    for _ in range(3000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
        monkeypatch.setattr(nd, "exec_prompt", lambda p, _t=text, **k: _t)
        out = m._assess("p", RULES, REFS)
        assert out["status"] in ("OK", "FAILED")
        if out["status"] == "OK":
            assert m._check_result(out, RULES, REFS) is not None


def test_hostile_json_does_not_blow_up(world):
    m = world.module
    for text in ["[" * 100000, '{"a":' * 5000, '"' * 100001, "9" * 100000, '{"findings":[' * 40]:
        ok, _ = m._try_json(text[:8192], 4)
        assert ok is False or text.startswith('"') or text.startswith("9")                # bounded: rejected or a harmless scalar
