#!/usr/bin/env python3
"""Start/stop the REAL genvm-manager (+ optionally the REAL LLM module and a fake OpenAI-compatible provider).
    source .real-engine/env.sh && python tools/real_engine/services.py up [--llm] | down | status"""
import json, os, signal, socket, subprocess, sys, time
from pathlib import Path

HOME = Path(os.environ.get("GVM_HOME", Path(__file__).resolve().parents[2] / ".real-engine"))
CFG, INSTALL = HOME / "cfg", HOME / "install"
PIDS = CFG / "pids.json"
HERE = Path(__file__).resolve().parent


def listening(port):
    s = socket.socket(); s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port)); return True
    except OSError:
        return False
    finally:
        s.close()


def spawn(name, argv, port, env=None):
    if listening(port):
        print(f"{name}: already listening on {port}"); return None
    proc = subprocess.Popen(argv, stdout=open(CFG / f"{name}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True, env={**os.environ, **(env or {})})
    for _ in range(40):
        if listening(port):
            print(f"{name}: up on {port} (pid {proc.pid})"); return proc.pid
        time.sleep(0.5)
    sys.exit(f"{name} did not start; see {CFG / (name + '.log')}")


def up(with_llm):
    pids = json.loads(PIDS.read_text()) if PIDS.exists() else {}
    p = spawn("manager", [str(INSTALL / "bin/genvm-modules"), "manager", "--port", "3999", "--config", str(CFG / "genvm-manager.yaml")], 3999)
    if p: pids["manager"] = p
    if with_llm:
        (CFG / "llm_mode.txt").write_text((CFG / "llm_mode.txt").read_text() if (CFG / "llm_mode.txt").exists() else "yes")
        p = spawn("fake_provider", [sys.executable, str(HERE / "fake_provider.py")], 8099, {"GVM_CFG": str(CFG)})
        if p: pids["fake_provider"] = p
        p = spawn("llm_module", [str(INSTALL / "bin/genvm-modules"), "llm", "--config", str(CFG / "llm.yaml")], 3031, {"OPENAIKEY": "dummy"})
        if p: pids["llm_module"] = p
    PIDS.write_text(json.dumps(pids))


def down():
    pids = json.loads(PIDS.read_text()) if PIDS.exists() else {}
    for name, pid in pids.items():
        try:
            os.killpg(pid, signal.SIGKILL); print(f"{name}: stopped")
        except ProcessLookupError:
            pass
    PIDS.write_text("{}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "up": up("--llm" in sys.argv)
    elif cmd == "down": down()
    else: print({"manager:3999": listening(3999), "llm_module:3031": listening(3031), "fake_provider:8099": listening(8099)})
