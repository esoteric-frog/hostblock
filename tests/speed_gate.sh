#!/bin/bash
# Measures name lookup speed on this Mac with 310,000 extra /etc/hosts lines,
# more than all four groups together. Run: sudo tests/speed_gate.sh
# The lines use .invalid names, go after everything else in the file, and are
# removed at the end. Nothing inside the hostblock fence is touched.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
HOSTS=/private/etc/hosts
NEW="$HOSTS.speedgate-new"
BACKUP="$HOSTS.speedgate-backup"
[ ! -e "$BACKUP" ] || { echo "$BACKUP exists: an earlier run did not finish. Copy it over $HOSTS, then delete it." >&2; exit 1; }
cp -p "$HOSTS" "$BACKUP"

flush() { dscacheutil -flushcache; killall -HUP mDNSResponder; sleep "$1"; }

restore() {
  cp -p "$BACKUP" "$NEW" && mv -f "$NEW" "$HOSTS" && rm -f "$BACKUP"
  flush 1
  echo "hosts file restored"
}
trap restore EXIT

measure() {
  /usr/bin/python3 - <<'EOF'
import socket
import statistics
import time

NAMES = ["apple.com", "wikipedia.org", "github.com", "cloudflare.com", "mozilla.org",
         "python.org", "debian.org", "kernel.org", "example.com", "iana.org"]


def ms(name):
    start = time.perf_counter()
    try:
        socket.getaddrinfo(name, 443)
    except OSError:
        pass
    return (time.perf_counter() - start) * 1000


first = statistics.median(ms(n) for n in NAMES)
second = statistics.median(ms(n) for n in NAMES)
print("%.1f %.1f" % (first, second))
EOF
}

flush 2
read -r FIRST0 SECOND0 < <(measure)

/usr/bin/python3 - "$HOSTS" "$NEW" <<'EOF'
import sys

src, dst = sys.argv[1], sys.argv[2]
with open(src, encoding="utf-8", errors="surrogateescape") as fh:
    body = fh.read()
if not body.endswith("\n"):
    body += "\n"
extra = "".join("%s\tg%06d.hostblock-speedgate.invalid\n" % (addr, i)
                for i in range(155000) for addr in ("127.0.0.1", "::1"))
with open(dst, "w", encoding="utf-8", errors="surrogateescape") as fh:
    fh.write(body + extra)
EOF
chown root:wheel "$NEW"
chmod 644 "$NEW"
mv -f "$NEW" "$HOSTS"
echo "loaded 310000 test lines; waiting 30 s for the Mac to settle"
flush 30

/usr/bin/python3 -c "import socket, sys; sys.exit(0 if socket.gethostbyname('g154999.hostblock-speedgate.invalid') == '127.0.0.1' else 1)" \
  || { echo "FAIL: the Mac did not load the test lines, so this run proves nothing"; exit 1; }

CPU="$(ps -axo %cpu=,comm= | awk '$2 ~ /mDNSResponder$/ {print $1; exit}')"
read -r FIRST1 SECOND1 < <(measure)

echo "lookup of 10 real sites, median ms   first try   second try"
echo "  before the test lines              $FIRST0        $SECOND0"
echo "  with 310000 test lines             $FIRST1        $SECOND1"
echo "mDNSResponder CPU 30 s after load: ${CPU:-0} %"

awk -v f0="$FIRST0" -v s0="$SECOND0" -v f1="$FIRST1" -v s1="$SECOND1" -v cpu="${CPU:-0}" 'BEGIN {
  ok = (s1 <= 2 * s0 + 20) && (f1 <= 2 * f0 + 50) && (cpu < 5)
  print (ok ? "PASS: lookups stay fast" : "FAIL: lookups got slow; do not turn all groups on")
  exit !ok
}'
