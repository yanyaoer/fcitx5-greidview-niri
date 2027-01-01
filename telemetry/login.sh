#!/usr/bin/env bash
# Run as the same user that deploys the Worker. Do not run via sudo.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export WRANGLER_SEND_METRICS=false WRANGLER_HIDE_BANNER=true
if ! command -v npm >/dev/null || ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 22 ? 0 : 1)'; then
  echo '请先安装 Node.js 24 和 npm。' >&2
  exit 1
fi
if [[ ! -x node_modules/.bin/wrangler ]] || ! node -e 'process.exit(require("./node_modules/wrangler/package.json").version === require("./package.json").devDependencies.wrangler ? 0 : 1)'; then
  npm ci --no-audit --no-fund
fi
cli=./node_modules/.bin/wrangler
case "${1:---device}" in
  --device) "$cli" login --device ;;
  --browser) "$cli" login ;;
  --check) ;;
  *) echo 'Usage: ./login.sh [--device|--browser|--check]' >&2; exit 2 ;;
esac
"$cli" whoami
