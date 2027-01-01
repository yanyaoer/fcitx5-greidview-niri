#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
config=$(realpath "${1:-$here}")
[[ -x "$config/node_modules/.bin/wrangler" && -f "$config/local.jsonc" ]] || {
    echo 'Specify the deployed telemetry directory with local.jsonc and Wrangler.' >&2
    exit 1
}
[[ "$config" =~ ^/[a-zA-Z0-9_./-]+$ ]] || exit 2
units="$HOME/.config/systemd/user"
lib="$HOME/.local/lib/hl-ime-export"
mkdir -p "$units" "$lib"
install -m600 "$here/export_local.py" "$lib/export_local.py"
cat >"$units/hl-ime-export.service" <<UNIT
[Unit]
Description=Archive HL Linux D1 aggregates and analyze candidate selection
[Service]
Type=oneshot
WorkingDirectory=$config
Environment=PATH=%h/.local/bin:%h/.local/share/mise/shims:/usr/local/bin:/usr/bin:/bin
UMask=0077
NoNewPrivileges=yes
TimeoutStartSec=120
ExecStart=/usr/bin/python3 -I %h/.local/lib/hl-ime-export/export_local.py
UNIT
cat >"$units/hl-ime-export.timer" <<'UNIT'
[Unit]
Description=Refresh HL Linux archive every six hours
[Timer]
OnCalendar=*-*-* 02,08,14,20:15:00 Asia/Shanghai
Persistent=true
AccuracySec=1min
[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now hl-ime-export.timer
systemctl --user restart hl-ime-export.service
systemctl --user list-timers hl-ime-export.timer --no-pager
