#!/bin/bash
# Privileged half of the install (macOS). Run via sudo.
# Installs the daemon, the CLI, the menu bar binary, and the LaunchDaemon.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB=/usr/local/libexec/hostblock
STATE="/Library/Application Support/hostblock"
LOGS=/Library/Logs/hostblock
LABEL=io.github.esoteric-frog.hostblockd
SOCK=/var/run/hostblock/sock
SYNC=io.github.esoteric-frog.hostblock-listsync

# BSD install has no -D: make directories first.
install -d -o root -g wheel -m 755 /usr/local/bin "$LIB" "$LIB/src" "$STATE" "$LOGS"
install -o root -g wheel -m 755 "$SRC/daemon/hostblockd"        "$LIB/hostblockd"
install -o root -g wheel -m 755 "$SRC/cli/hostblock"            /usr/local/bin/hostblock
install -o root -g wheel -m 755 "$SRC/build/hostblock-menubar"  "$LIB/hostblock-menubar"
install -o root -g wheel -m 644 "$SRC/launchd/$LABEL.plist"     "/Library/LaunchDaemons/$LABEL.plist"
install -o root -g wheel -m 644 "$SRC/launchd/$SYNC.plist"      "/Library/LaunchDaemons/$SYNC.plist"
touch "$LOGS/listsync.log"
chown nobody:admin "$LOGS/listsync.log"
chmod 644 "$LOGS/listsync.log"

# The macOS dialog that a person must answer before a new block. "allow-root" is
# off because the daemon that asks is root.
security authorizationdb write io.github.esoteric-frog.hostblock.add < "$SRC/agents/approval-right.plist"

# Rules for AI agents. Claude Code reads both from this admin-only folder.
CLAUDE="/Library/Application Support/ClaudeCode"
install -d -o root -g wheel -m 755 "$CLAUDE" "$CLAUDE/managed-settings.d"
install -o root -g wheel -m 644 "$SRC/agents/claude-managed-settings.json" "$CLAUDE/managed-settings.d/hostblock.json"
if [ ! -e "$CLAUDE/CLAUDE.md" ]; then
  install -o root -g wheel -m 644 "$SRC/AGENTS.md" "$CLAUDE/CLAUDE.md"
fi

# Keep a root-owned copy of the source for later reference.
rsync -a --delete --exclude build "$SRC/" "$LIB/src/"
chown -R root:wheel "$LIB/src"

# One-time snapshot of the pristine file, before hostblockd ever touches it.
[ -f /private/etc/hosts.pre-hostblock ] || cp -p /private/etc/hosts /private/etc/hosts.pre-hostblock

# (Re)load the daemon. `launchctl load` is deprecated; bootstrap/bootout is the modern pair.
launchctl bootout "system/$LABEL" 2>/dev/null || true
rm -f "$SOCK"          # stale socket from the old daemon; wait for the NEW one below
launchctl bootstrap system "/Library/LaunchDaemons/$LABEL.plist"
launchctl enable "system/$LABEL"

for i in $(seq 1 60); do [ -S "$SOCK" ] && break; sleep 0.5; done
launchctl print "system/$LABEL" | grep -E "state =|pid =" || true
[ -S "$SOCK" ] && echo "daemon socket up" || { echo "daemon socket missing; see $LOGS/hostblockd.log" >&2; tail -20 "$LOGS/hostblockd.log" >&2; exit 1; }

# The daily list job. It does nothing until a group is on.
launchctl bootout "system/$SYNC" 2>/dev/null || true
launchctl bootstrap system "/Library/LaunchDaemons/$SYNC.plist"
launchctl enable "system/$SYNC"
