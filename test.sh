#!/bin/bash
# Runs the real daemon and CLI in a sandbox (HOSTBLOCK_TEST_ROOT): no root, no
# change to the real /etc/hosts. Checks add, refusal, and tamper reversion.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
ROOT="$(mktemp -d /tmp/hb.XXXXXX)"     # short path: AF_UNIX socket limit is 104 bytes
export HOSTBLOCK_TEST_ROOT="$ROOT"
mkdir -p "$ROOT/etc"
printf '127.0.0.1\tlocalhost\n' > "$ROOT/etc/hosts"

python3 -u daemon/hostblockd > "$ROOT/daemon.log" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null; rm -rf "$ROOT"' EXIT
for _ in $(seq 1 50); do [ -S "$ROOT/run/sock" ] && break; sleep 0.1; done

fail() { echo "FAIL: $1"; cat "$ROOT/daemon.log"; exit 1; }
HOSTS="$ROOT/etc/hosts"

python3 cli/hostblock add https://example.com/page >/dev/null
grep -q $'127.0.0.1\twww.example.com' "$HOSTS" || fail "add did not write www.example.com"
grep -q $'::1\texample.com' "$HOSTS" || fail "add did not write the IPv6 line"
grep -q $'127.0.0.1\tlocalhost' "$HOSTS" || fail "lines outside the fence were lost"

python3 cli/hostblock add 203.0.113.7 2>/dev/null && fail "an IP address was accepted"
python3 cli/hostblock remove example.com 2>/dev/null && fail "a remove verb exists"

sed -i '' '/example.com/d' "$HOSTS"                     # tamper: edit in place
sleep 0.6
grep -q $'127.0.0.1\texample.com' "$HOSTS" || fail "edit was not reverted"

rm "$HOSTS"                                             # tamper: delete the file
sleep 0.6
grep -q $'127.0.0.1\texample.com' "$HOSTS" || fail "delete was not reverted"
grep -q $'127.0.0.1\tlocalhost' "$HOSTS" || fail "localhost was not restored"

python3 cli/hostblock status --json | grep -q '"hostsInSync": true' || fail "status not in sync"

# a second daemon must refuse to start, and leave the first one serving
python3 -u daemon/hostblockd > "$ROOT/second.log" 2>&1 && fail "a second daemon started"
grep -q "another hostblockd is running" "$ROOT/second.log" || fail "second daemon exited for another reason"
python3 cli/hostblock status --json | grep -q '"ok": true' || fail "first daemon stopped serving"
echo "PASS: add, refuse, no remove, revert edit, revert delete"

# --- timed rules (the test clock is the file $ROOT/now) ---
echo "2026-11-30T08:59" > "$ROOT/now"                    # a Monday
python3 cli/hostblock schedule timed.example --days mon-fri --from 09:00 --to 17:00 --block during --yes >/dev/null \
  || fail "schedule refused a good rule"
! grep -q $'127.0.0.1\ttimed.example' "$HOSTS" || fail "during rule blocked before the window"
python3 cli/hostblock schedule timed.example --days mon --from 09:00 --to 09:00 --block during --yes 2>/dev/null \
  && fail "from == to was accepted"
python3 cli/hostblock schedule example.com --days mon --from 09:00 --to 17:00 --block during --yes \
  | grep -q "permanently blocked" || fail "timed rule on a permanent site was not 'already'"
python3 cli/hostblock unschedule timed.example 2>/dev/null && fail "an unschedule verb exists"
python3 cli/hostblock list | grep -q "timed.example" || fail "list does not show the timed rule"
echo "PASS: schedule CLI"

echo "2026-11-30T09:00" > "$ROOT/now"; sleep 1.5         # tick is 1 s in test mode
grep -q $'127.0.0.1\ttimed.example' "$HOSTS" || fail "during rule did not block at 09:00"
python3 cli/hostblock blocked --json | grep -q '"timed.example": "2026-11-30T17:00"' \
  || fail "blocked --json does not say it opens at 17:00"

sed -i '' '/timed.example/d' "$HOSTS"; sleep 0.6          # tamper while the rule blocks
grep -q $'127.0.0.1\ttimed.example' "$HOSTS" || fail "hand edit of a timed line was not reverted"

python3 cli/hostblock schedule outside.example --days mon-fri --from 09:00 --to 17:00 --block outside --yes >/dev/null
! grep -q $'127.0.0.1\toutside.example' "$HOSTS" || fail "outside rule blocked inside the window"

echo "2026-11-30T17:00" > "$ROOT/now"; sleep 1.5
! grep -q $'127.0.0.1\ttimed.example' "$HOSTS" || fail "during rule still blocked at 17:00"
grep -q $'127.0.0.1\toutside.example' "$HOSTS" || fail "outside rule did not block at 17:00"
grep -q $'127.0.0.1\tlocalhost' "$HOSTS" || fail "tick lost lines outside the fence"
tail -1 "$ROOT/var/audit.log" | grep -q $'\tschedule\t' || fail "the tick was not audited as a schedule change"

python3 cli/hostblock schedule night.example --days mon --from 22:00 --to 07:00 --block during --yes >/dev/null
echo "2026-12-01T06:59" > "$ROOT/now"; sleep 1.5          # Tuesday morning
grep -q $'127.0.0.1\tnight.example' "$HOSTS" || fail "overnight rule did not block Tuesday 06:59"
echo "PASS: timed rules follow the clock, tamper revert, overnight"

# --- automatic list (the list is the local file $ROOT/list.txt) ---
LIST="$ROOT/list.txt"
export HOSTBLOCK_LIST_FILE="$LIST"
printf '# a comment\n0.0.0.0 0.0.0.0\n0.0.0.0 auto-one.example\n0.0.0.0 www.auto-two.example\n0.0.0.0 github.com\n' > "$LIST"

python3 cli/hostblock sync-list | grep -q "is off" || fail "sync-list did not say the list is off"
! grep -q "auto-one.example" "$HOSTS" || fail "list names were written while the list was off"

python3 cli/hostblock autoblock --yes >/dev/null || fail "autoblock refused"
grep -q $'127.0.0.1\twww.auto-one.example' "$HOSTS" || fail "autoblock did not write www.auto-one.example"
grep -q $'::1\tauto-two.example' "$HOSTS" || fail "the bare name of a www list row was not blocked"
! grep -q $'\tgithub.com' "$HOSTS" || fail "a protected name was blocked"
grep -q $'127.0.0.1\tlocalhost' "$HOSTS" || fail "the list lost lines outside the fence"
grep -q $'127.0.0.1\texample.com' "$HOSTS" || fail "the list lost a hand-made block"

printf '0.0.0.0 auto-three.example\n' >> "$LIST"
python3 cli/hostblock sync-list | grep -q " 1 new, " || fail "second sync did not add only the new name"
python3 cli/hostblock status --json | grep -q '"autoDomains": 3' || fail "status does not count 3 list sites"

sed -i '' '/auto-one.example/d' "$HOSTS"; sleep 0.6
grep -q $'127.0.0.1\tauto-one.example' "$HOSTS" || fail "hand edit of a list line was not reverted"

python3 cli/hostblock blocked --json | grep -q '"example.com"' || fail "blocked --json lost the hand-made block"
! python3 cli/hostblock blocked --json | grep -q "auto-one" || fail "blocked --json shows list names"
python3 cli/hostblock list | grep -q "3 sites from the automatic list" || fail "list does not count the list sites"

: > "$LIST"
python3 cli/hostblock sync-list 2>/dev/null && fail "an empty list was accepted"
grep -q $'127.0.0.1\tauto-three.example' "$HOSTS" || fail "an empty list removed a block"
python3 cli/hostblock autoblock-off 2>/dev/null && fail "an off verb exists"
echo "PASS: automatic list on, sync, protected names, revert, no off verb"
