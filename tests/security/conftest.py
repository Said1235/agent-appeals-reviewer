"""Re-export the direct-test harness (World, faithful LLM mock) for the security suite."""
import importlib.util
import sys
from pathlib import Path

_direct = Path(__file__).resolve().parents[1] / "direct"
sys.path.insert(0, str(_direct))
_spec = importlib.util.spec_from_file_location("direct_conftest", _direct / "conftest.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

World, CONTRACT, T0, T0_UNIX = _mod.World, _mod.CONTRACT, _mod.T0, _mod.T0_UNIX
faithful_llm_mock, world, bare = _mod.faithful_llm_mock, _mod.world, _mod.bare
import helpers as H  # noqa: E402,F401  (tests/direct/helpers.py)
