#!/bin/bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
xcrun swiftc -framework Cocoa menubar/PanelBehavior.swift menubar/CLI.swift menubar/SetupWindow.swift tests/menubar/main.swift -o "$OUT/t"
"$OUT/t" "$@"
