#!/bin/bash
# Run only inside an admitted, network-isolated FORGE build environment.
set -euo pipefail
umask 077
test "$#" = 3
core=$(realpath "$1")
candidate=$(realpath "$2")
expected_candidate="$3"
[[ "$expected_candidate" =~ ^[0-9a-f]{40}$ ]]
test "$(git -C "$candidate" rev-parse HEAD)" = "$expected_candidate"
test -z "$(git -C "$candidate" status --porcelain --untracked-files=all)"
test "$(sha256sum "$core/web/package-lock.json" | cut -d' ' -f1)" = e78a97cd57011dc7f6358de90ff3be97a9bb8459cfa02db3f45629677ea5011c
test "$(git -C "$core" rev-parse HEAD)" = 1e7dfdd155f4f959447b659fe739777e9c88e2e7
test "$(node --version)" = v24.24.0
test "$(npm --version)" = 11.21.3
test "$(ls /sys/class/net | sort | tr '\n' ' ')" = "lo "
test -z "$(git -C "$core" status --porcelain --untracked-files=all)"
test -f "$candidate/adapters/keystone-web/ExtensionServices.tsx"
cp "$candidate/adapters/keystone-web/ExtensionServices.tsx" "$core/web/src/components/"
cp "$candidate/adapters/keystone-web/ExtensionServices.test.ts" "$core/web/src/components/"
python3 - "$core/web/src/App.tsx" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
needle = '<Services services={services} onOpen={(s) => setOpenServiceId(s.id)} />'
if s.count(needle) != 1:
    raise SystemExit("unsupported upstream integration point")
p.write_text('import { ExtensionServices } from "@/components/ExtensionServices"\n'
             + s.replace(needle, needle + '\n          <ExtensionServices />'))
PY
cd "$core/web"
export npm_config_ignore_scripts=true npm_config_offline=true
npm ci --offline --ignore-scripts --no-audit --no-fund
export GOMAXPROCS=2 RAYON_NUM_THREADS=2 TOKIO_WORKER_THREADS=2 UV_THREADPOOL_SIZE=2
npm run typecheck
npm run lint -- --threads 2
npm test -- --maxWorkers=2
npm run build
sha256sum ../src/keystone/ui/index.html
