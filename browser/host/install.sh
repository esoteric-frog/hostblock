#!/bin/sh
# Registers the hostblock helper with Helium. Optional $1: NativeMessagingHosts folder.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="${1:-$HOME/Library/Application Support/net.imput.helium/NativeMessagingHosts}"
EXT_ID="$(cat "$HERE/../extension/EXTENSION_ID")"
chmod +x "$HERE/hostblock_host.py"
mkdir -p "$DIR"
python3 - "$DIR/io.github.esoteric_frog.hostblock.json" "$HERE/hostblock_host.py" "$EXT_ID" <<'EOF'
import json, sys
out, path, ext = sys.argv[1:]
json.dump({"name": "io.github.esoteric_frog.hostblock", "description": "hostblock realign helper",
           "path": path, "type": "stdio", "allowed_origins": [f"chrome-extension://{ext}/"]},
          open(out, "w"), indent=2)
EOF
echo "Installed to $DIR"
