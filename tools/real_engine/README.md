# Real-engine harness

Runs your contract on the REAL GenVM v0.4 executor + manager + LLM module (only the LLM provider is fake). Direct Mode and `genvm-lint validate`
use desktop Python with a mocked WASI module and do NOT run GenVM's header loader, WASM CPython, real storage or the real `run_nondet_default`.

Protocol facts the harness encodes (learned from the executor, ADR 013 and the manager's host):
* A request that supplies `code` is a **deployment** (`is_init`); its entry payload may only have keys `args` / `kwargs` (NO `""` key).
  `#get-schema` is a second call on the deployed contract: calldata `{"": "#get-schema"}`.
* Entry calldata: `{"": method, "args": [...], "kwargs": {...}}`.
* Leader mode = `is_sync=False` without `leader_public_data`; validator mode = `is_sync=False` + the leader's `result_leader_public_data`.
* Validator disagreement is NOT a result code: the host is notified (`notify_nondet_disagreement`); the harness exposes it as `res.disagreed` (None = agreed).
* The host protocol must come from the same tag as the executor. `v0.6.0-rc14` needs `is_init` inside the message (`GVM_IS_INIT_FIELD=1`, set by `env.sh`).
* A total provider outage (HTTP 5xx/429 from every backend) is a FATAL module error: the transaction aborts (`INTERNAL_ERROR`), no `NondetException` reaches the contract.

Not covered: a live Studio, fees, real models, multi-validator rotation.
