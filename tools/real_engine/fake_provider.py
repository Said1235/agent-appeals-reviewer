"""Fake OpenAI-compatible provider for the REAL llm module. Its reply is the text mapped to the mode in $GVM_CFG/llm_mode.txt
(edit REPLIES for your contract; the tests switch mode between leader and validator runs to script disagreement)."""
import os
from pathlib import Path
from aiohttp import web

MODE = Path(os.environ.get("GVM_CFG", ".")) / "llm_mode.txt"
REPLIES = {"empty": "", **{'spam_not': '{"findings": [{"rule_id": "SPAM", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}]}', 'r_not': '{"findings": [{"rule_id": "R00", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "R01", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "R02", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "R03", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "R04", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}]}'}, "yes": '{"verdict": "YES"}', **{'est_not': '{"findings": [{"rule_id": "HARASSMENT", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "SPAM", "finding": "VIOLATION_ESTABLISHED", "reason_code": "DIRECT_TEXT_MATCH", "evidence_refs": []}]}', 'not_not': '{"findings": [{"rule_id": "HARASSMENT", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "SPAM", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}]}', 'est_est': '{"findings": [{"rule_id": "HARASSMENT", "finding": "VIOLATION_ESTABLISHED", "reason_code": "DIRECT_TEXT_MATCH", "evidence_refs": []}, {"rule_id": "SPAM", "finding": "VIOLATION_ESTABLISHED", "reason_code": "DIRECT_TEXT_MATCH", "evidence_refs": []}]}', 'garbage': 'I cannot comply', 'fenced': '```json\n{"findings": [{"rule_id": "HARASSMENT", "finding": "VIOLATION_NOT_ESTABLISHED", "reason_code": "NO_POLICY_MATCH", "evidence_refs": []}, {"rule_id": "SPAM", "finding": "VIOLATION_ESTABLISHED", "reason_code": "DIRECT_TEXT_MATCH", "evidence_refs": []}]}\n```', 'verdict': '{"verdict": "ACTION_UPHELD"}'}}


async def chat(request):
    await request.json()
    _m = MODE.read_text().strip() if MODE.exists() else "yes"
    if _m == "http500": return web.Response(status=500, text="upstream error")
    if _m == "http429": return web.Response(status=429, text="rate limited")
    content = REPLIES.get(MODE.read_text().strip() if MODE.exists() else "yes", REPLIES["yes"])
    return web.json_response({"id": "x", "object": "chat.completion", "created": 0, "model": "gpt-4o",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

app = web.Application(); app.router.add_post("/{tail:.*}", chat)
web.run_app(app, host="127.0.0.1", port=8099, print=None)
