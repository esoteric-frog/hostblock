#!/bin/sh
# Registers the hostblock helper with Helium and with Chrome's folder (Search and
# other browsers that run Chrome extensions read it). Optional $1: one folder only.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
EXT_ID="$(cat "$HERE/../extension/EXTENSION_ID")"
[ -x "$HERE/hostblock_host.py" ] || chmod +x "$HERE/hostblock_host.py"
SUP="$HOME/Library/Application Support"
[ $# -gt 0 ] || set -- "$SUP/net.imput.helium/NativeMessagingHosts" "$SUP/Google/Chrome/NativeMessagingHosts"
for DIR in "$@"; do
mkdir -p "$DIR"
python3 - "$DIR/io.github.esoteric_frog.hostblock.json" "$HERE/hostblock_host.py" "$EXT_ID" <<'EOF'
import json, sys
out, path, ext = sys.argv[1:]
json.dump({"name": "io.github.esoteric_frog.hostblock", "description": "hostblock realign helper",
           "path": path, "type": "stdio", "allowed_origins": [f"chrome-extension://{ext}/"]},
          open(out, "w"), indent=2)
EOF
echo "Installed to $DIR"
done
