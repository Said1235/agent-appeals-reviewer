"""Phase 13.2: model-based testing. REF is an independent, spec-level model (no code or table copied from the contract).
Random call sequences are replayed on the contract and on REF; success/failure, error-code class and every observable field must agree.
On failure the seed and the full operation trace are printed (replay with the seed; shrink by truncating the trace)."""
import datetime
import random
import re

import pytest
import helpers as H
from helpers import oracle
from test_cases import _iso

CAPS = {"SPAM": 2, "HARASSMENT": 3}
RULEIDS = ["SPAM", "HARASSMENT"]
ACTORS = ["owner", "mod", "mod2", "subject", "other", "stranger"]
FINDING_OF = {"EST": "VIOLATION_ESTABLISHED", "NOT": "VIOLATION_NOT_ESTABLISHED", "IND": "INDETERMINATE"}


def policy_doc(k):
    return H.policy() if k == 1 else H.policy(name=f"Policy v{k}")   # v1 is the policy World.setup() published


class Ref:
    def __init__(self, owner):
        self.owner, self.pending, self.mods, self.versions, self.window, self.now = owner, None, set(), [], 604800, 1796083200
        self.cases = {}

    # each op returns (ok: bool, codes: set[str])  -- codes = every reason that INDEPENDENTLY forbids the call
    def check_owner(self, a): return set() if a == self.owner else {"NOT_OWNER"}

    def publish(self, a, kind, k):
        bad = self.check_owner(a)
        if kind == "bad": bad |= {"BAD_POLICY_SCHEMA", "BAD_POLICY_JSON", "BAD_POLICY_NAME", "BAD_POLICY_RULES"}
        if kind == "dup" and self.versions: bad |= {"POLICY_UNCHANGED"}
        if not bad and kind == "new": self.versions.append(k)
        return (not bad, bad)

    def set_window(self, a, s):
        bad = self.check_owner(a)
        if not 86400 <= s <= 31536000: bad |= {"BAD_APPEAL_WINDOW"}
        if not bad: self.window = s
        return (not bad, bad)

    def add_mod(self, a, t):
        bad = self.check_owner(a)
        if t in self.mods: bad |= {"ALREADY_REGISTERED"}
        if not bad: self.mods.add(t)
        return (not bad, bad)

    def remove_mod(self, a, t):
        bad = self.check_owner(a)
        if t not in self.mods: bad |= {"NOT_AGENT"}
        if not bad: self.mods.discard(t)
        return (not bad, bad)

    def transfer(self, a, t):
        bad = self.check_owner(a)
        if not bad: self.pending = t
        return (not bad, bad)

    def accept(self, a):
        if self.pending is not None and a == self.pending:
            self.owner, self.pending = a, None
            return (True, set())
        return (False, {"NOT_PENDING_OWNER"})

    def record(self, a, subject, rank, kind):
        bad = set()
        if a not in self.mods: bad |= {"NOT_AGENT"}
        if not self.versions: bad |= {"POLICY_NOT_CONFIGURED"}
        if subject == a: bad |= {"SELF_DECISION"}
        if rank < 1 or rank > 4: bad |= {"BAD_ACTION_RANK"}
        elif rank > max(CAPS.values()): bad |= {"DECISION_EXCEEDS_POLICY"}
        if kind == "stale_policy" and len(self.versions) > 1: bad |= {"POLICY_HASH_MISMATCH"}
        if kind == "empty_content": bad |= {"BAD_CONTENT"}
        if not bad:
            cid = len(self.cases) + 1
            self.cases[cid] = dict(subject=subject, mod=a, ver=len(self.versions), rank=rank, created=self.now, deadline=self.now + self.window, state="DECISION_RECORDED", outcome="", final_rank=-1)
        return (not bad, bad)

    def appeal(self, a, cid, stmt_ok):
        c = self.cases.get(cid); bad = set()
        if c is None: return (False, {"CASE_NOT_FOUND"})
        if a != c["subject"] or a == c["mod"]: bad |= {"NOT_SUBJECT"}
        if c["state"] == "APPEAL_SUBMITTED": bad |= {"APPEAL_ALREADY_SUBMITTED"}
        elif c["state"] != "DECISION_RECORDED": bad |= {"INVALID_STATE"}
        if self.now > c["deadline"]: bad |= {"APPEAL_WINDOW_CLOSED"}
        if not stmt_ok: bad |= {"BAD_STATEMENT"}
        if not bad: c["state"] = "APPEAL_SUBMITTED"
        return (not bad, bad)

    def resolve(self, a, cid, tampered, model):
        c = self.cases.get(cid)
        if c is None: return (False, {"CASE_NOT_FOUND"})
        if c["state"] == "DECISION_RECORDED": return (False, {"NOT_APPEALED"})
        if c["state"] != "APPEAL_SUBMITTED": return (False, {"INVALID_STATE"})
        if tampered: return (False, {"DECISION_COMMITMENT_MISMATCH"})
        if model == "garbage": return (False, {"LLM_UNUSABLE"})
        out, rank = oracle({r: FINDING_OF[model[r]] for r in RULEIDS}, c["rank"], CAPS)
        c["outcome"] = out
        c["state"] = {"DECISION_UPHELD": "DECISION_UPHELD", "DECISION_REVERSED": "DECISION_REVERSED", "DECISION_MODIFIED": "DECISION_MODIFIED", "INDETERMINATE": "APPEAL_INDETERMINATE"}[out]
        c["final_rank"] = rank if out != "INDETERMINATE" else -1
        return (True, set())

    def close(self, a, cid):
        c = self.cases.get(cid)
        if c is None: return (False, {"CASE_NOT_FOUND"})
        bad = set()
        if c["state"] != "DECISION_RECORDED": bad |= {"INVALID_STATE"}
        elif self.now <= c["deadline"]: bad |= {"APPEAL_WINDOW_OPEN"}
        if not bad: c["state"] = "UNAPPEALED_CLOSED"
        return (not bad, bad)


import collections
COVER = collections.Counter()


def code_of(exc):
    m = re.search(r"\[(?:EXPECTED|LLM_ERROR)\] ([A-Z_0-9]+)", str(exc))
    return m.group(1) if m else str(exc)


@pytest.mark.parametrize("seed", range(120))
def test_random_call_sequences_match_the_reference_model(world, seed):
    rnd = random.Random(seed)
    W = world
    who = {n: getattr(W, n) for n in ACTORS}
    ref = Ref(W.owner)
    ref.mods = {W.mod}; ref.versions = [1]                                      # World.setup(): agent registered + policy v1
    names = {id(v): k for k, v in who.items()}
    trace = []
    pol_counter = [1]
    cur_policy = [policy_doc(1)]
    case_policy = {}
    cases_data = {}

    def S(name): return who[name]
    def actor(op=None, cid=None):
        """biased choice: the *right* actor most of the time so that success paths are reached, a random one otherwise"""
        if rnd.random() < 0.35: return rnd.choice(ACTORS)
        if op in ("publish", "window", "addmod", "rmmod", "transfer"): return "owner"
        if op == "record": return rnd.choice(["mod", "mod", "mod2"])
        if op in ("appeal",) and cid in ref.cases: return next(n for n in ACTORS if who[n] == ref.cases[cid]["subject"]) if any(who[n] == ref.cases[cid]["subject"] for n in ACTORS) else "subject"
        if op == "accept" and ref.pending is not None: return next((n for n in ACTORS if who[n] == ref.pending), "owner")
        return rnd.choice(ACTORS)

    def check(label, ok, exc, rres):
        rok, codes = rres
        trace.append((label, ok, None if exc is None else code_of(exc)))
        COVER[(label.split('(')[0], ok)] += 1
        if not ok: COVER[('code', code_of(exc))] += 1
        if ok and label.startswith('resolve'): COVER[('verdict', W.case(int(label.split(',')[1]))['state'])] += 1
        assert ok == rok, f"seed={seed} {label}: contract ok={ok} ({exc}) but model ok={rok} expected-codes={codes}\ntrace={trace}"
        if not ok:
            assert code_of(exc) in codes, f"seed={seed} {label}: error {code_of(exc)} not in model-forbidden set {codes}\ntrace={trace}"

    def call(fn):
        try:
            fn(); return True, None
        except Exception as e:
            return False, e

    for step in range(40):
        op = rnd.choice(["warp", "warp", "publish", "window", "addmod", "rmmod", "transfer", "accept", "record", "record", "record", "appeal", "appeal", "resolve", "resolve", "close"])
        a = actor(op)
        if op == "warp":
            ref.now += rnd.choice([1, 60, 60, 3600, 3600, 86400, 604801 if rnd.random() < 0.15 else 120]); W.vm.warp(_iso(ref.now)); trace.append(("warp", ref.now)); continue
        if op == "publish":
            kind = rnd.choice(["new", "new", "dup", "bad"])
            if kind == "new":
                pol_counter[0] += 1; doc = policy_doc(pol_counter[0]); k = pol_counter[0]
            elif kind == "dup": doc, k = cur_policy[0], None
            else: doc, k = {"schema_version": 1}, None
            rres = ref.publish(S(a) if False else who[a], kind, k)
            ok, exc = call(lambda: (W.as_(S(a)).__enter__(), None)[1] if False else _as(W, S(a), lambda: W.c.publish_policy(H.pj(doc))))
            if ok and kind == "new": cur_policy[0] = doc
            if not ok and kind == "new" and rres[0] is False and codes_has_only_auth(rres): pass
            check(f"publish({a},{kind})", ok, exc, rres)
        elif op == "window":
            s = rnd.choice([0, 3600, 86399, 86400, 604800, 31536000, 31536001]); rres = ref.set_window(who[a], s)
            ok, exc = call(lambda: _as(W, S(a), lambda: W.c.set_appeal_window(s))); check(f"window({a},{s})", ok, exc, rres)
        elif op in ("addmod", "rmmod"):
            t = who[rnd.choice(["mod", "mod2", "other", "subject"])]
            rres = ref.add_mod(who[a], t) if op == "addmod" else ref.remove_mod(who[a], t)
            fn = (lambda: W.c.register_agent(t, "agent-1.0")) if op == "addmod" else (lambda: W.c.deregister_agent(t))
            ok, exc = call(lambda: _as(W, S(a), fn)); check(f"{op}({a},{names.get(id(t), '?')})", ok, exc, rres)
        elif op == "transfer":
            t = who[rnd.choice(ACTORS)]; rres = ref.transfer(who[a], t)
            ok, exc = call(lambda: _as(W, S(a), lambda: W.c.transfer_ownership(t))); check(f"transfer({a})", ok, exc, rres)
        elif op == "accept":
            rres = ref.accept(who[a]); ok, exc = call(lambda: _as(W, S(a), lambda: W.c.accept_ownership())); check(f"accept({a})", ok, exc, rres)
        elif op == "record":
            subj = who[rnd.choice(["subject", "subject", "other", "stranger", "mod"])]; rank = rnd.choice([0, 1, 2, 2, 3, 3, 3, 4, 5])
            kind = rnd.choice(["ok", "ok", "ok", "stale_policy", "empty_content"])
            doc = cur_policy[0] if kind != "stale_policy" else policy_doc(1)
            if kind == "stale_policy" and pol_counter[0] == 1 and len(ref.versions) == 1: kind = "ok"
            content = "" if kind == "empty_content" else f"post {step} {seed}"
            rres = ref.record(who[a], subj, rank, kind)
            n_before = len(ref.cases)
            ok, exc = call(lambda: _as(W, S(a), lambda: W.c.record_agent_decision(**W.inputs(subject=subj, severity=rank, policy_json=H.pj(doc), content=content, rationale="why", evidence_json=H.NO_EV, context="", rule_ids=list(RULEIDS)))))
            check(f"record({a},rank={rank},{kind})", ok, exc, rres)
            if ok:
                cid = len(ref.cases); cases_data[cid] = dict(content=content, policy=H.pj(doc))
        elif op in ("appeal", "resolve", "close"):
            cid = rnd.choice(list(range(0, len(ref.cases) + 2))) if rnd.random() < 0.3 else (rnd.randint(1, len(ref.cases)) if ref.cases else 0)
            a = actor(op, cid)
            if op == "appeal":
                stmt_ok = rnd.random() < 0.9; rres = ref.appeal(who[a], cid, stmt_ok)
                ok, exc = call(lambda: _as(W, S(a), lambda: W.c.submit_appeal(cid, "my statement" if stmt_ok else " ", H.NO_EV)))
                check(f"appeal({a},{cid})", ok, exc, rres)
            elif op == "close":
                rres = ref.close(who[a], cid); ok, exc = call(lambda: _as(W, S(a), lambda: W.c.close_unappealed_case(cid))); check(f"close({a},{cid})", ok, exc, rres)
            else:
                tampered = rnd.random() < 0.15; model = rnd.choice(["garbage", {"SPAM": "EST", "HARASSMENT": "NOT"}, {"SPAM": "NOT", "HARASSMENT": "NOT"}, {"SPAM": "IND", "HARASSMENT": "EST"}, {"SPAM": "EST", "HARASSMENT": "IND"}, {"SPAM": "NOT", "HARASSMENT": "IND"}])
                rres = ref.resolve(who[a], cid, tampered, model)
                W.mock("garbage" if model == "garbage" else H.reply([H.finding(r, FINDING_OF[model[r]], {"EST": "DIRECT_TEXT_MATCH", "NOT": "NO_POLICY_MATCH", "IND": "INSUFFICIENT_CONTEXT"}[model[r]]) for r in RULEIDS]))
                d = cases_data.get(cid, dict(content="x", policy=H.pj(policy_doc(1))))
                ok, exc = call(lambda: _as(W, S(a), lambda: W.c.resolve_appeal(case_id=cid, policy_json=d["policy"], content=d["content"] + ("!" if tampered else ""), context="", rationale="why",
                                                                                agent_evidence_json=H.NO_EV, appeal_statement="my statement", appeal_evidence_json=H.NO_EV)))
                check(f"resolve({a},{cid},tampered={tampered},{model})", ok, exc, rres)
        # ---- observable-state equivalence after EVERY step
        cfg = W.c.get_configuration()
        assert cfg["owner"] == ref.owner.as_hex and cfg["next_case_id"] == len(ref.cases) + 1 and cfg["appeal_window_seconds"] == ref.window, f"seed={seed}\ntrace={trace}"
        for cid, rc in ref.cases.items():
            got = W.case(cid)
            assert (got["state"], got["outcome"] if got["outcome"] != "INDETERMINATE" else "INDETERMINATE", got["final_rank"], got["appeal_deadline"], got["subject"]) == \
                   (rc["state"], rc["outcome"], rc["final_rank"], rc["deadline"], rc["subject"].as_hex), f"seed={seed} case {cid}\ntrace={trace}"


def _as(W, who, fn):
    with W.as_(who):
        return fn()


def codes_has_only_auth(_):
    return False


def test_zz_sequences_actually_reach_successes_failures_and_every_terminal_state():
    if not COVER:
        pytest.skip("run together with the sequence tests")
    for op in ("publish", "window", "addmod", "rmmod", "transfer", "accept", "record", "appeal", "resolve", "close"):
        assert COVER[(op, True)] >= 3 and COVER[(op, False)] >= 3, (op, COVER)
    for st_ in ("DECISION_UPHELD", "DECISION_REVERSED", "APPEAL_INDETERMINATE"):
        assert COVER[("verdict", st_)] >= 1, (st_, COVER)
    for code in ("NOT_OWNER", "NOT_AGENT", "CASE_NOT_FOUND", "NOT_SUBJECT", "INVALID_STATE", "APPEAL_WINDOW_CLOSED", "APPEAL_WINDOW_OPEN", "LLM_UNUSABLE", "DECISION_COMMITMENT_MISMATCH", "NOT_APPEALED", "POLICY_UNCHANGED", "DECISION_EXCEEDS_POLICY"):
        assert COVER[("code", code)] >= 1, (code, COVER)
    print("COVERAGE", dict(sorted((str(k), v) for k, v in COVER.items())))
