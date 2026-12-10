#!/usr/bin/env bash
# Installs the REAL GenVM executor + manager + LLM module locally (Linux x86-64, ~0.5 GB download, needs git, curl, python3 with pyyaml).
# Usage: tools/real_engine/setup_real_engine.sh [RELEASE]      default RELEASE = v0.6.0-rc14
# RELEASE is a tag of github.com/genlayerlabs/genvm-manager. The genlayer-dev skill places the v0.4 executor of Studio v0.123 in v0.6.0-rc14.
# After it finishes:  source .real-engine/env.sh
set -euo pipefail
REL="${1:-v0.6.0-rc14}"
KIT="$(cd "$(dirname "$0")/../.." && pwd)"
GVM_HOME="${GVM_HOME:-$KIT/.real-engine}"
BASE="https://github.com/genlayerlabs/genvm-manager/releases/download/$REL"
mkdir -p "$GVM_HOME"/{dl,cfg}
cd "$GVM_HOME/dl"
[ -s amd64.tar.xz ]     || curl -fL --retry 3 -o amd64.tar.xz     "$BASE/genvm-amd64-linux.tar.xz"
[ -s universal.tar.xz ] || curl -fL --retry 3 -o universal.tar.xz "$BASE/genvm-universal.tar.xz"
rm -rf "$GVM_HOME/install" "$GVM_HOME/universal"; mkdir -p "$GVM_HOME/install" "$GVM_HOME/universal"
tar -xf amd64.tar.xz     -C "$GVM_HOME/install"
tar -xf universal.tar.xz -C "$GVM_HOME/universal"
ln -sfn "$GVM_HOME/universal/runners" "$GVM_HOME/install/runners"          # the executor looks for ../../../runners
chmod +x "$GVM_HOME"/install/bin/* "$GVM_HOME"/install/executor/*/bin/*
# the binaries are linked against musl; the bundle ships musl's loader as lib/libc.so
if [ ! -e /lib/ld-musl-x86_64.so.1 ]; then
  ln -s "$GVM_HOME/install/lib/libc.so" /lib/ld-musl-x86_64.so.1 || { echo "NEED ROOT:  sudo ln -s $GVM_HOME/install/lib/libc.so /lib/ld-musl-x86_64.so.1"; exit 1; }
fi
# the host protocol MUST come from the same tag as the executor (rc14 needs `is_init` inside the message; newer ones derive it)
[ -d "$GVM_HOME/host" ] || git clone -q --depth 1 --branch "$REL" https://github.com/genlayerlabs/genvm-manager.git "$GVM_HOME/host"
python3 - "$GVM_HOME" <<'PY'
import json, sys, yaml
home = sys.argv[1]
mgr = {'threads': 4, 'blocking_threads': 48, 'log_disable': 'tracing*,polling*,tungstenite*,tokio_tungstenite*', 'log_level': 'info',
       'manifest_path': f'{home}/install/data/manifest.yaml', 'chainforks_path': f'{home}/install/data/genvm-chainforks.json',
       'default_network': 'dev', 'permits': None, 'execution_retention': '5m', 'max_message_bytes': 67108864}
open(f'{home}/cfg/genvm-manager.yaml', 'w').write('\n'.join(f'{k}: {json.dumps(v)}' for k, v in mgr.items()) + '\n')
cfg = yaml.safe_load(open(f'{home}/install/config/genvm-module-llm.yaml'))
for b in cfg['backends'].values(): b['enabled'] = False
cfg['backends']['openai'] = {'enabled': True, 'host': 'http://127.0.0.1:8099', 'provider': 'openai-compatible', 'key': 'dummy',
    'models': {'gpt-4o': {'supports_json': True, 'supports_image': False, 'meta': {}}}, 'meta': {'priority': 1}}
cfg['timeout'] = '20s'
open(f'{home}/cfg/llm.yaml', 'w').write(yaml.safe_dump(cfg, sort_keys=False, width=200))
PY
{
  echo "export GVM_HOME=\"$GVM_HOME\" GVM_INSTALL=\"$GVM_HOME/install\" GVM_CFG=\"$GVM_HOME/cfg\" GVM_TESTS_RUNNER=\"$GVM_HOME/host/tests/runner\""
  grep -q "is_init" "$GVM_HOME/host/tests/runner/origin/base_host.py" && echo "export GVM_IS_INIT_FIELD=1" || true
  echo "export GENVM_VERSION=$REL"
} > "$GVM_HOME/env.sh"
"$GVM_HOME"/install/executor/v0.4.0-rc1/bin/genvm --version
echo "OK. Next:  source $GVM_HOME/env.sh && python tools/real_engine/services.py up --llm"
