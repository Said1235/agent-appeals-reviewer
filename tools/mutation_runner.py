"""Generic mutation tester: python tools/mutation_runner.py contracts/X.py tools/mutants_X.py
A mutants file defines MUTANTS = [(name, old_snippet, new_snippet), ...]. For each, the contract is changed in a COPY
of the project and `pytest tests/direct -x -q` must FAIL (KILLED). SURVIVED means a test is missing (or the mutant is
equivalent: analyse it, never ignore it)."""
import os, importlib.util, os, shutil, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
contract = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("mutants", sys.argv[2]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
_a, _b = (int(x) for x in os.environ.get('MUT_RANGE', '0:9999').split(':'))
for i, (name, old, new) in enumerate(mod.MUTANTS):
    if not (_a <= i < _b): continue
    d = Path(tempfile.mkdtemp(prefix="mut_"))
    shutil.copytree(root, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".real-engine", "artifacts", ".git"))
    target = d / contract
    src = target.read_text()
    if old not in src:
        print(f"{i:2d} {name}: PATTERN-NOT-FOUND"); continue
    target.write_text(src.replace(old, new, 1))
    killer = None
    for stage in os.environ.get("MUT_STAGES", os.environ.get("MUT_TESTS", "tests/direct")).split(";"):   # cheap stage first; later stages only for survivors
        r = subprocess.run([sys.executable, "-m", "pytest", *stage.split(), "-q", "-x", "-p", "no:cacheprovider"], cwd=d, capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            killer = stage.split()[0] + " :: " + next((l.split("::")[1] for l in r.stdout.splitlines() if l.startswith("FAILED") and "::" in l), "collection/error")
            break
    print(f"{i:2d} {name}: {'KILLED by ' + killer if killer else 'SURVIVED'}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
