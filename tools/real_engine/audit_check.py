"""AUDIT scenarios on the REAL GenVM executor (fake LLM provider): provider HTTP failures, validator behaviour on failures,
sender-vs-origin identity, transaction-time boundaries, hostile input in the real runtime.
    source .real-engine/env.sh && python tools/real_engine/services.py up --llm && python tools/real_engine/audit_check.py"""
import asyncio, json, os, pickle, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gvm_harness as h
from origin import calldata as gc
from origin.calldata import Address

OWNER, AGENT, SUBJ, STR = (Address("0x" + n * 20) for n in ("11", "a1", "b1", "c1"))
MODE = Path(os.environ["GVM_CFG"]) / "llm_mode.txt"
RULES = [{"id": "SPAM", "description": "No spam.", "violation_criteria": "Repeated promotion.", "max_severity": 2},
         {"id": "HARASSMENT", "description": "No abuse.", "violation_criteria": "Targeted abuse.", "max_severity": 3}]
POLICY = json.dumps({"schema_version": 1, "name": "P", "rules": RULES})
EV_M = json.dumps({"items": [{"id": "E1", "description": "earlier", "content": "Buy my coins"}]})
EV_A = json.dumps({"items": [{"id": "A1", "description": "reply", "content": "I was joking."}]})
NOW = ["2026-11-25T00:00:00Z"]
ORIGIN = [None]
results = []
_orig_message = h._message


def _message(address, sender=h.SENDER, is_init=False):
    m = _orig_message(address, sender, is_init)
    m["transaction_timestamp"] = NOW[0]
    if ORIGIN[0] is not None:
        m["origin_address"] = ORIGIN[0]
    return m


h._message = _message


def check(name, ok, detail=""):
    results.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {name}  {detail}", flush=True)


def cd(m, *a): return gc.encode({"": m, "args": list(a)})
async def call(sp, sender, m, *a, write=False, is_sync=True, lpd=None):
    return await h._execute(sp, code=None, calldata=cd(m, *a), sender=sender, apply_changes=write, is_sync=is_sync, leader_public_data=lpd)
def err(r): return str(r.result_data)
def bundle(cid=1): return (cid, POLICY, "Buy my coins now!!!", "ctx", "why", EV_M, "A joke.", EV_A)


async def safe(coro):
    try:
        return await coro, None
    except Exception as e:
        return None, e


async def main():
    code = Path("contracts/agent_appeals_reviewer.py").read_bytes()
    work = Path(tempfile.mkdtemp()); base = work / "base.pickle"; base.write_bytes(pickle.dumps(h.MockStorage()))
    assert (await h._execute(base, code=code, calldata=gc.encode({}), sender=OWNER)).result_kind.name == "RETURN"
    for s, m, a in ((OWNER, "register_agent", (AGENT, "agent-1.0")), (OWNER, "publish_policy", (POLICY,))):
        assert (await call(base, s, m, *a, write=True)).result_kind.name == "RETURN"
    r = await call(base, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM", "HARASSMENT"], "Buy my coins now!!!", "ctx", "PROMO", "why", EV_M, write=True); assert r.result_data == 1
    r = await call(base, SUBJ, "submit_appeal", 1, "A joke.", EV_A, write=True); assert r.result_kind.name == "RETURN"
    n = [0]
    def fresh():
        n[0] += 1; p = work / f"c{n[0]}.pickle"; shutil.copy(base, p); return p
    async def state(sp):
        v = await call(sp, STR, "get_case", 1); return v.result_data

    # ---- provider HTTP failures (leader)
    for mode in ("http500", "http429", "empty", "garbage"):
        MODE.write_text(mode); sp = fresh()
        r, e = await safe(call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False)); d = await state(sp)
        failed = e is not None or r.result_kind.name != "RETURN"
        check(f"leader, provider mode '{mode}': transaction does not succeed and the case is untouched", failed and d["state"] == "APPEAL_SUBMITTED" and d["outcome"] == "" and d["findings"] == [],
              (type(e).__name__ if e else r.result_kind.name) + " " + (err(r)[:60] if r else str(e)[:60]))
    # ---- retry after failure succeeds exactly once
    sp = fresh(); MODE.write_text("http500"); await safe(call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False))
    MODE.write_text("est_not"); r = await call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False)
    r2, e2 = await safe(call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False))
    check("after a provider outage a retry succeeds once; a duplicate resolution is rejected", r.result_kind.name == "RETURN" and (await state(sp))["state"] == "DECISION_UPHELD" and (e2 is not None or r2.result_kind.name != "RETURN"))
    # ---- validator behaviour (good leader, failing validator provider)
    sp = fresh(); MODE.write_text("est_not"); lead = await call(sp, STR, "resolve_appeal", *bundle(), is_sync=False)
    for mode in ("http500", "http429", "empty", "garbage"):
        MODE.write_text(mode); r, e = await safe(call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=lead.result_leader_public_data))
        agreed = (e is None) and r.disagreed is None and r.result_kind.name == "RETURN"
        check(f"good leader + validator provider '{mode}': validator does NOT agree", not agreed, (type(e).__name__ + ":" + str(e)[:50]) if e else f"kind={r.result_kind.name} disagreed={r.disagreed}")
    # ---- failing leader, validator success / same failure
    MODE.write_text("garbage"); badlead = await call(fresh(), STR, "resolve_appeal", *bundle(), is_sync=False)
    check("leader returns a structured failure (garbage) rather than raising", badlead.result_kind.name != "ERROR_FATAL" and badlead.result_leader_public_data is not None, badlead.result_kind.name)
    sp = fresh(); MODE.write_text("est_not"); r, e = await safe(call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=badlead.result_leader_public_data))
    check("leader failure + validator success: DISAGREE", e is None and r.disagreed is not None, f"disagreed={getattr(r, 'disagreed', None)} {e}")
    MODE.write_text("garbage"); r, e = await safe(call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=badlead.result_leader_public_data))
    check("leader failure + validator same failure: agree on the failure (transaction then reverts, nothing stored)", e is None and r.disagreed is None, f"disagreed={getattr(r, 'disagreed', None)}")

    # ---- immediate caller vs original submitter
    sp = fresh(); ORIGIN[0] = OWNER
    r = await call(sp, STR, "publish_policy", json.dumps({"schema_version": 1, "name": "X", "rules": RULES}), write=True)
    r2 = await call(sp, STR, "register_agent", STR, "agent-1.0", write=True)
    check("sender=stranger, origin=OWNER: owner functions are rejected (origin is not authority)", r.result_kind.name != "RETURN" and "NOT_OWNER" in err(r) and "NOT_OWNER" in err(r2))
    r3 = await call(sp, STR, "submit_appeal", 1, "x", EV_A, write=True)
    ORIGIN[0] = SUBJ; r4 = await call(sp, STR, "submit_appeal", 1, "x", EV_A, write=True)
    check("sender=stranger, origin=SUBJECT: appeal rejected (NOT_SUBJECT / state)", r4.result_kind.name != "RETURN" and ("NOT_SUBJECT" in err(r4)))
    ORIGIN[0] = STR; r5 = await call(sp, OWNER, "register_agent", STR, "agent-1.0", write=True)
    check("sender=OWNER, origin=stranger: accepted (the immediate caller is the authority)", r5.result_kind.name == "RETURN", err(r5)[:50]); ORIGIN[0] = None

    # ---- transaction-time boundaries on the real runtime
    sp = fresh(); d = (await state(sp)); dl = d["appeal_deadline"]
    import datetime
    iso = lambda u: datetime.datetime.fromtimestamp(u, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sp2 = fresh()
    r = await call(sp2, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM"], "second", "", "PROMO", "why", EV_M, write=True)
    d2 = (await call(sp2, STR, "get_case", 2)).result_data; dl2 = d2["appeal_deadline"]
    for off, ok in ((0, True), (1, False)):
        NOW[0] = "2026-11-25T00:00:00Z"
        spx = fresh(); await call(spx, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM"], "second", "", "PROMO", "why", EV_M, write=True)
        NOW[0] = iso(dl2 + off); r = await call(spx, SUBJ, "submit_appeal", 2, "late?", EV_A, write=True)
        check(f"real runtime: appeal at deadline{'+%d' % off if off else ''} {'accepted' if ok else 'rejected'}", (r.result_kind.name == "RETURN") == ok, err(r)[:60])
    NOW[0] = "2026-11-25T00:00:00Z"
    spx = fresh(); await call(spx, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM"], "second", "", "PROMO", "why", EV_M, write=True)
    NOW[0] = iso(dl2); r = await call(spx, STR, "close_unappealed_case", 2, write=True)
    check("real runtime: closure AT the deadline second rejected (window still open)", r.result_kind.name != "RETURN" and "APPEAL_WINDOW_OPEN" in err(r))
    NOW[0] = iso(dl2 + 1); r = await call(spx, STR, "close_unappealed_case", 2, write=True); v = (await call(spx, STR, "get_case", 2)).result_data
    check("real runtime: closure one second later -> UNAPPEALED_CLOSED, no outcome", r.result_kind.name == "RETURN" and v["state"] == "UNAPPEALED_CLOSED" and v["outcome"] == "", v["state"])
    NOW[0] = "2026-11-25T00:00:00Z"

    # ---- F-01: two REAL instances (different contract addresses), identical actors and inputs
    ADDR_B = Address("0x" + "cd" * 20); base_b = work / "inst_b.pickle"; base_b.write_bytes(pickle.dumps(h.MockStorage()))
    assert (await h._execute(base_b, code=code, calldata=gc.encode({}), sender=OWNER, address=ADDR_B)).result_kind.name == "RETURN"
    async def callb(sender, m, *a): return await h._execute(base_b, code=None, calldata=cd(m, *a), sender=sender, address=ADDR_B, apply_changes=True, is_sync=True, leader_public_data=None)
    await callb(OWNER, "register_agent", AGENT, "agent-1.0"); await callb(OWNER, "publish_policy", POLICY)
    rb = await callb(AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM", "HARASSMENT"], "Buy my coins now!!!", "ctx", "PROMO", "why", EV_M)
    cb = (await h._execute(base_b, code=None, calldata=cd("get_case", 1), sender=STR, address=ADDR_B, apply_changes=False, is_sync=True, leader_public_data=None)).result_data
    ca = await state(base)
    check("two real instances, identical inputs -> DIFFERENT action commitments (no cross-instance replay)", rb.result_data == 1 and ca["decision_commitment"] != cb["decision_commitment"], f"{ca['decision_commitment'][:12]} vs {cb['decision_commitment'][:12]}")

    # ---- hostile input in the real runtime
    sp = fresh(); big = "<script>" * 40000
    r = await call(sp, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM"], big, "", "PROMO", "why", EV_M, write=True)
    check("320 KB content rejected cheaply (BAD_CONTENT)", r.result_kind.name != "RETURN" and "BAD_CONTENT" in err(r), err(r)[:40])
    lone = '{"items":[{"id":"E1","description":"d","content":"\\ud800"}]}'
    r = await call(sp, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM"], "c", "", "PROMO", "why", lone, write=True)
    check("lone-surrogate JSON escape -> controlled BAD_ENCODING in the real runtime", r.result_kind.name != "RETURN" and "BAD_ENCODING" in err(r), err(r)[:50])
    huge = '{"schema_version":1,"name":"n","rules":[{"id":"A","description":"d","violation_criteria":"c","max_severity":' + "9" * 5000 + "}]}"
    r = await call(sp, OWNER, "publish_policy", huge, write=True)
    check("5000-digit integer -> controlled user error (no VM crash)", r.result_kind.name == "USER_ERROR" or "BAD_POLICY" in err(r), f"{r.result_kind.name} {err(r)[:50]}")
    deep = '{"schema_version":1,"name":"n","rules":' + "[" * 500 + "]" * 500 + "}"
    r = await call(sp, OWNER, "publish_policy", deep, write=True)
    check("500-deep nesting -> controlled BAD_POLICY_JSON", r.result_kind.name != "RETURN" and "BAD_POLICY_JSON" in err(r), err(r)[:50])
    print(f"\n{sum(results)}/{len(results)} audit checks behaved as expected on the real engine"); sys.exit(0 if all(results) else 1)

asyncio.run(main())
