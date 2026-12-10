"""Real GenVM executor scenarios for contracts/agent_appeals_reviewer.py (fake LLM provider).
    source .real-engine/env.sh && python tools/real_engine/services.py up --llm && python tools/real_engine/agent_check.py"""
import asyncio, json, os, pickle, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gvm_harness as h
from origin import calldata as gc
from origin.calldata import Address

OWNER, AGENT, SUBJ, STR = (Address("0x" + n * 20) for n in ("11", "a1", "b1", "c1"))
MODE = Path(os.environ["GVM_CFG"]) / "llm_mode.txt"
RULES = [{"id": "SPAM", "description": "No spam.", "criteria": "x", "max_severity": 2}]
RULES = [{"id": "SPAM", "description": "No spam.", "violation_criteria": "Repeated promotion.", "max_severity": 2},
         {"id": "HARASSMENT", "description": "No abuse.", "violation_criteria": "Targeted abuse.", "max_severity": 3}]
POLICY = json.dumps({"schema_version": 1, "name": "Agent charter", "rules": RULES})
EV_D = json.dumps({"items": [{"id": "E1", "description": "agent trace", "content": "flagged: promo link x3"}]})
EV_A = json.dumps({"items": [{"id": "A1", "description": "reply", "content": "It was a quoted example."}]})
res = []


def check(n, ok, d=""):
    res.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {n}  {d}", flush=True)


def cd(m, *a): return gc.encode({"": m, "args": list(a)})
async def call(sp, s, m, *a, write=False, is_sync=True, lpd=None):
    return await h._execute(sp, code=None, calldata=cd(m, *a), sender=s, apply_changes=write, is_sync=is_sync, leader_public_data=lpd)
def bundle(): return (1, POLICY, "Buy my coins now!!!", "ctx", "flagged as promo", EV_D, "A joke.", EV_A)


async def main():
    code = Path("contracts/agent_appeals_reviewer.py").read_bytes()
    work = Path(tempfile.mkdtemp()); base = work / "b.pickle"; base.write_bytes(pickle.dumps(h.MockStorage()))
    r = await h._execute(base, code=code, calldata=gc.encode({}), sender=OWNER)
    check("zero-argument deploy on the real executor", r.result_kind.name == "RETURN")
    r = await call(base, STR, "register_agent", AGENT, "triage-bot-2.1", write=True); check("non-owner cannot register an agent", r.result_kind.name != "RETURN" and "NOT_OWNER" in str(r.result_data))
    r = await call(base, OWNER, "register_agent", AGENT, "bad version!", write=True); check("invalid version label rejected", r.result_kind.name != "RETURN" and "BAD_VERSION_LABEL" in str(r.result_data))
    r = await call(base, OWNER, "register_agent", AGENT, "triage-bot-2.1", write=True); check("owner registers agent with a version label", r.result_kind.name == "RETURN")
    await call(base, OWNER, "publish_policy", POLICY, write=True)
    r = await call(base, AGENT, "record_agent_decision", SUBJ, 2, POLICY, ["SPAM", "HARASSMENT"], "Buy my coins now!!!", "ctx", "PROMO", "flagged as promo", EV_D, write=True)
    check("agent records a decision (case id 1)", r.result_kind.name == "RETURN" and r.result_data == 1)
    c = (await call(base, STR, "get_case", 1)).result_data
    check("decision carries the agent version and is bound by a commitment", c["agent_version"] == "triage-bot-2.1" and len(c["decision_commitment"]) == 64, c["agent_version"])
    r = await call(base, SUBJ, "submit_appeal", 1, "A joke.", EV_A, write=True); check("subject appeals", r.result_kind.name == "RETURN")
    n = [0]
    def fresh():
        n[0] += 1; p = work / f"c{n[0]}.pickle"; shutil.copy(base, p); return p
    # leader commits an outcome; track record is updated
    MODE.write_text("est_not"); sp = fresh()
    r = await call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False)
    c = (await call(sp, STR, "get_case", 1)).result_data; rec = (await call(sp, STR, "get_agent_record", AGENT)).result_data
    check("permissionless resolution commits DECISION_UPHELD", r.result_kind.name == "RETURN" and c["state"] == "DECISION_UPHELD", c["state"])
    check("agent track record: 1 decision, 1 upheld", rec["decisions"] == 1 and rec["upheld"] == 1 and rec["version"] == "triage-bot-2.1", str(rec))
    # validators
    sp = fresh(); lead = await call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=None)
    MODE.write_text("est_not"); same = await call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=lead.result_leader_public_data)
    MODE.write_text("not_not"); diff = await call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=lead.result_leader_public_data)
    MODE.write_text("garbage"); bad = await call(sp, STR, "resolve_appeal", *bundle(), is_sync=False, lpd=lead.result_leader_public_data)
    check("validator with identical independent findings agrees", same.disagreed is None)
    check("validator with different findings disagrees", diff.disagreed is not None)
    check("validator with unusable output disagrees", bad.disagreed is not None)
    # failures never touch the record
    MODE.write_text("garbage"); sp = fresh()
    r = await call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False)
    c = (await call(sp, STR, "get_case", 1)).result_data; rec = (await call(sp, STR, "get_agent_record", AGENT)).result_data
    check("unusable model output: case stays APPEAL_SUBMITTED and the track record is untouched", r.result_kind.name != "RETURN" and c["state"] == "APPEAL_SUBMITTED" and rec["upheld"] == 0 and rec["decisions"] == 1)
    MODE.write_text("est_not"); sp = fresh()
    r = await call(sp, STR, "resolve_appeal", 1, POLICY, "Buy my coins now!!", "ctx", "flagged as promo", EV_D, "A joke.", EV_A, write=True, is_sync=False)
    check("tampered content rejected before any LLM call", r.result_kind.name != "RETURN" and "DECISION_COMMITMENT_MISMATCH" in str(r.result_data))
    # upgrade does not rewrite history
    sp = fresh(); await call(sp, OWNER, "deregister_agent", AGENT, write=True); await call(sp, OWNER, "register_agent", AGENT, "triage-bot-3.0", write=True)
    r = await call(sp, STR, "resolve_appeal", *bundle(), write=True, is_sync=False)
    c = (await call(sp, STR, "get_case", 1)).result_data
    check("after an agent upgrade the old decision still resolves with its ORIGINAL version", r.result_kind.name == "RETURN" and c["agent_version"] == "triage-bot-2.1" and c["state"] == "DECISION_UPHELD")
    print(f"\n{sum(res)}/{len(res)} checks behaved as expected on the real engine"); sys.exit(0 if all(res) else 1)

asyncio.run(main())
