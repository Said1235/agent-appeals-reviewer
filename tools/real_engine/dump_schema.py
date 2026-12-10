"""What Studio runs to load a contract: deploy (is_init) then #get-schema, on the REAL executor.
    python tools/real_engine/dump_schema.py contracts/X.py [out.json] [--ctor '["arg"]']   (services must be up)"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gvm_harness as h

args = [a for a in sys.argv[1:] if not a.startswith("--")]
ctor = json.loads(sys.argv[sys.argv.index("--ctor") + 1]) if "--ctor" in sys.argv else None
if ctor is not None: args = [a for a in args if a != sys.argv[sys.argv.index("--ctor") + 1]]
dep, call = asyncio.run(h.deploy_then_call(Path(args[0]).read_bytes(), ctor_args=ctor))
print("deploy:", dep.result_kind.name, "|", "get-schema:", call.result_kind.name if call else "NOT RUN")
if dep.result_kind.name != "RETURN":
    sys.exit(f"deployment failed: {dep.result_data}\n{(dep.stderr or '')[-1200:]}")
if call is None or call.result_kind.name != "RETURN":
    sys.exit(f"get-schema failed: {call.result_data if call else ''}")
schema = json.loads(call.result_data)
print("ctor:", schema["ctor"])
for name, m in sorted(schema["methods"].items()):
    print(f"  {'view ' if m.get('readonly') else 'write'} {name}({', '.join(f'{p[0]}:{p[1]}' for p in m.get('params', []))}) -> {m.get('ret')}")
if len(args) > 1: json.dump(schema, open(args[1], "w"), indent=1, sort_keys=True)
