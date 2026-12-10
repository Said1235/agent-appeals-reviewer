"""Scripted real-engine scenarios for contracts/notary.py (template: copy and adapt for a new contract).
    source .real-engine/env.sh && python tools/real_engine/services.py up --llm && python tools/real_engine/example_check.py contracts/notary.py"""
import asyncio, os, pickle, sys, tempfile, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gvm_harness as h
from origin import calldata as gc
from origin.calldata import Address
A = Address("0x" + "11" * 20)
MODE = Path(os.environ["GVM_CFG"]) / "llm_mode.txt"
results = []
def check(name, ok, detail=""):
    results.append(ok); print(f"[{'PASS' if ok else 'FAIL'}] {name}  {detail}")
def cd(method, *args): return gc.encode({"": method, "args": list(args)})
async def call(sp, method, *args, write=False, is_sync=True, lpd=None):
    return await h._execute(sp, code=None, calldata=cd(method, *args), sender=A, apply_changes=write, is_sync=is_sync, leader_public_data=lpd)
async def main():
    code = Path(sys.argv[1] if len(sys.argv) > 1 else "contracts/notary.py").read_bytes()
    dep, sch = await h.deploy_then_call(code)
    schema = json.loads(sch.result_data) if sch is not None and isinstance(sch.result_data, str) else {}
    check("deploy (zero args) + #get-schema on the REAL executor", dep.result_kind.name == "RETURN" and sch is not None and sch.result_kind.name == "RETURN", f"methods={sorted(schema.get('methods', {}))}")
    work = Path(tempfile.mkdtemp()); base = work / "base.pickle"; base.write_bytes(pickle.dumps(h.MockStorage()))
    r = await h._execute(base, code=code, calldata=gc.encode({}), sender=A); assert r.result_kind.name == "RETURN"
    r = await call(base, "submit_claim", "c1", "Water boils at 100 C.", write=True); check("submit_claim", r.result_kind.name == "RETURN", str(r.result_data)[:80])
    import shutil
    def fresh(tag): p = work / f"{tag}.pickle"; shutil.copy(base, p); return p
    # leader approves + commits
    MODE.write_text("yes"); sp = fresh("a"); r = await call(sp, "evaluate_claim", "c1", write=True, is_sync=False)
    v = await call(sp, "get_claim", "c1"); d = v.result_data if isinstance(v.result_data, dict) else {}
    check("leader 'yes' commits verdict YES / EVALUATED", r.result_kind.name == "RETURN" and d.get("verdict") == "YES" and d.get("state") == "EVALUATED", str(d)[:100])
    # validator agrees / disagrees
    sp = fresh("b"); MODE.write_text("yes"); lr = await call(sp, "evaluate_claim", "c1", is_sync=False)
    MODE.write_text("fenced"); vr_other = await call(sp, "evaluate_claim", "c1", is_sync=False, lpd=lr.result_leader_public_data)
    MODE.write_text("yes"); vr_same = await call(sp, "evaluate_claim", "c1", is_sync=False, lpd=lr.result_leader_public_data)
    check("validator with the same answer agrees", vr_same.result_kind.name == "RETURN" and vr_same.disagreed is None, f"disagreed={vr_same.disagreed}")
    check("validator with a different answer DISAGREES", vr_other.disagreed is not None, f"disagreed={vr_other.disagreed}")
    # unusable model output reverts, nothing stored
    MODE.write_text("garbage"); sp = fresh("c"); r = await call(sp, "evaluate_claim", "c1", write=True, is_sync=False)
    v = await call(sp, "get_claim", "c1"); d = v.result_data if isinstance(v.result_data, dict) else {}
    check("unusable model text => tx fails (USER_ERROR) and claim stays OPEN", r.result_kind.name != "RETURN" and d.get("state") == "OPEN", f"{r.result_kind.name}: {str(r.result_data)[:90]}")
    print(f"\n{sum(results)}/{len(results)} checks behaved as expected on the real engine")
asyncio.run(main())
