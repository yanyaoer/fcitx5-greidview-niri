#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export WRANGLER_SEND_METRICS=false WRANGLER_HIDE_BANNER=true
wrangler=./node_modules/.bin/wrangler
if [[ ! -x "$wrangler" ]]; then npm ci --no-fund --no-audit; fi
npm test
"$wrangler" deploy --dry-run
if [[ ${1:-} == --dry-run ]]; then exit 0; fi
if [[ ${1:-} != --deploy || $# != 2 || ! -f $2 ]]; then
  echo "Use --dry-run or --deploy /absolute/path/to/drive.json" >&2; exit 2
fi
node - "$2" <<'NODE'
const fs=require("node:fs"),path=require("node:path");
const f=fs.realpathSync(process.argv[2]);
if(!path.isAbsolute(process.argv[2])||f.startsWith(path.resolve("..")+"/")||(fs.statSync(f).mode & 0o077))
  throw Error("Use an absolute private file outside the repository, mode 600");
let keys;
try {keys=JSON.parse(fs.readFileSync(f,"utf8"))} catch {throw Error("Invalid JSON")}
const names=["CLIENT_ID","CLIENT_SECRET","REFRESH_TOKEN","FOLDER_ID"];
if(!keys||Object.keys(keys).length!==4||names.some(k=>typeof keys[k]!=="string"||!keys[k].trim()))
  throw Error("Check Drive secret fields");
NODE
database_id() {
  "$wrangler" d1 list --json | node -e 'let d=JSON.parse(require("node:fs").readFileSync(0)); console.log(d.find(x=>x.name==="hl-linux-metrics")?.uuid||"")'
}
id=$(database_id)
if [[ -z $id ]]; then
  "$wrangler" d1 create hl-linux-metrics --update-config=false
  id=$(database_id)
fi
[[ $id =~ ^[a-fA-F0-9-]{36}$ ]] || exit 1
sed "s/00000000-0000-0000-0000-000000000000/$id/" wrangler.jsonc >local.jsonc
"$wrangler" d1 execute hl-linux-metrics -c local.jsonc --remote --file schema.sql --yes
"$wrangler" deploy -c local.jsonc --secrets-file "$2"
