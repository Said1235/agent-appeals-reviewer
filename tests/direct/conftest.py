import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import helpers as H  # noqa: E402

CONTRACT = "contracts/agent_appeals_reviewer.py"
T0 = "2026-12-01T00:00:00Z"
T0_UNIX = 1796083200  # int(datetime(2026,12,1,tzinfo=utc).timestamp())


@pytest.fixture(autouse=True)
def faithful_llm_mock(monkeypatch):
    """WORKAROUND for genlayer-test 0.30.0 + GenVM v0.4 (see guide 12.3): deliver mocked LLM text UNPARSED, like the real node."""
    import gltest.direct.wasi_mock as wm

    original = wm._handle_llm_request

    def faithful(vm, data):
        response = vm._match_llm_mock(data.get("prompt", ""))
        if response is not None:
            return {"ok": response}
        return original(vm, data)

    monkeypatch.setattr(wm, "_handle_llm_request", faithful)


class World:
    """Test harness around one deployed AgentAppealsReviewer instance."""

    def __init__(self, vm, contract):
        from genlayer.types import Address

        self.vm, self.c = vm, contract
        self.A = lambda n: Address("0x" + f"{n:02x}" * 20)
        self.owner = Address(vm.sender)
        self.mod, self.mod2, self.subject, self.other, self.stranger = (self.A(n) for n in (0xA1, 0xA2, 0xB1, 0xB2, 0xC1))
        self.module = sys.modules["_contract_agent_appeals_reviewer"]
        raw = vm._contract_address
        self.addr = Address(raw).as_hex if isinstance(raw, (bytes, bytearray)) else raw.as_hex
        vm.warp(T0)

    # ---- actors
    def as_(self, who):
        return self.vm.prank(who)

    def setup(self, rules=None):
        with self.as_(self.owner):
            self.c.register_agent(self.mod, "agent-1.0")
            self.c.publish_policy(H.pj(H.policy(rules)))
        return self

    # ---- default case inputs
    def inputs(self, **o):
        d = dict(
            subject=self.subject, severity=2, policy_json=H.pj(H.policy()), rule_ids=["SPAM", "HARASSMENT"],
            content="Buy my coins now!!! Buy my coins now!!!", context="Thread about gardening.", reason_code="PROMO",
            rationale="Repeated promotion in a gardening thread.", evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best price")),
        )
        d.update(o)
        return d

    def record(self, who=None, **o) -> int:
        with self.as_(who or self.mod):
            return self.c.record_agent_decision(**self.inputs(**o))

    def appeal(self, case_id, who=None, statement="It was a joke about gardening coins.", evidence=None):
        with self.as_(who or self.subject):
            self.c.submit_appeal(case_id, statement, evidence if evidence is not None else H.ev(("A1", "my reply", "I was joking.")))

    def bundle(self, case_id, **o):
        d = dict(
            case_id=case_id, policy_json=H.pj(H.policy()), content="Buy my coins now!!! Buy my coins now!!!",
            context="Thread about gardening.", rationale="Repeated promotion in a gardening thread.",
            agent_evidence_json=H.ev(("E1", "earlier post", "Buy my coins, best price")),
            appeal_statement="It was a joke about gardening coins.", appeal_evidence_json=H.ev(("A1", "my reply", "I was joking.")),
        )
        d.update(o)
        return d

    def mock(self, text):
        self.vm.clear_mocks()
        self.vm.mock_llm(H.PROMPT_RE, text)

    def resolve(self, case_id, who=None, **o):
        with self.as_(who or self.stranger):
            self.c.resolve_appeal(**self.bundle(case_id, **o))

    def full_case(self, spec=None, **rec_over) -> int:
        cid = self.record(**rec_over)
        self.appeal(cid)
        self.mock(H.reply_for(spec or {"SPAM": H.EST, "HARASSMENT": H.NOT}))
        return cid

    def case(self, cid):
        return self.c.get_case(cid)


@pytest.fixture
def world(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)  # ZERO constructor arguments
    direct_vm.check_pickling = True  # leader_fn / validator_fn must be cloudpickle-able
    return World(direct_vm, contract).setup()


@pytest.fixture
def bare(direct_vm, direct_deploy):
    """Deployed but NOT configured (no agent, no policy)."""
    contract = direct_deploy(CONTRACT)
    return World(direct_vm, contract)
