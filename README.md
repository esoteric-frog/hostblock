<p align="center">
  <img src="./assets/readme/icon.svg" width="88" alt="hostblock icon: a white shield on a dark rounded square">
</p>

<h1 align="center">hostblock</h1>

<p align="center">
  <b>An append-only website blocker for macOS: once a site is in, it stays in.</b><br>
  A root daemon owns a fenced section of <code>/etc/hosts</code>, reverts edits in ~150 ms, and has no remove command.
</p>

<p align="center">
  <a href="https://github.com/esoteric-frog/hostblock/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/esoteric-frog/hostblock/ci.yml?branch=main&style=flat-square&label=tests&color=238636" alt="CI tests"></a>
  <img src="https://img.shields.io/badge/macOS-11%2B-1F252F?style=flat-square&logo=apple&logoColor=white" alt="Platform: macOS 11 or later">
  <img src="https://img.shields.io/badge/Python%203%20%2B%20Swift-stdlib%20only-3776AB?style=flat-square&logo=python&logoColor=white" alt="Language: Python 3 stdlib and Swift">
  <a href="https://github.com/esoteric-frog/hostblock/releases/latest"><img src="https://img.shields.io/github/v/release/esoteric-frog/hostblock?style=flat-square&color=0A84FF&label=release" alt="Latest release"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-5A7D86?style=flat-square" alt="License: MIT"></a>
</p>

<p align="center">
  <img src="./assets/readme/hero.png" width="100%" alt="Live screenshot of hostblock on macOS showing the menu bar shield popover previewing four /etc/hosts lines for example.com, the Timed rule mode for weekday hours, and the frosted-glass Realignment page replacing a blocked reddit.com tab.">
</p>

---

## Quick start

Requires macOS with Xcode Command Line Tools (`xcode-select --install`).

```sh
git clone https://github.com/esoteric-frog/hostblock.git
cd hostblock
./install.sh
```

The setup window opens. Choose what to block, and lock it.

Click the shield in the menu bar, type a site, review the exact `127.0.0.1` and `::1` lines, and confirm. The root daemon writes the block into `/etc/hosts`, flushes the macOS DNS cache, watches `/private/etc` with `kqueue`, and puts the fence back within ~150 ms if anything edits, replaces, truncates, or deletes the file.

---

## Major features

### 1. Permanent menu bar shield (no list, no undo)

Click the monochrome shield in your menu bar to block a distraction in seconds without ever seeing your blocklist.

<p align="center">
  <img src="./assets/readme/menubar-confirm.png" width="360" alt="Real screenshot of the hostblock menu bar popover asking Block example.com permanently? and previewing the four 127.0.0.1 and ::1 lines for example.com and www.example.com.">
</p>

- **Exact diff preview:** Every block shows the exact four `/etc/hosts` lines (`127.0.0.1` and `::1` for both apex and `www.`) and requires confirmation before writing.
- **Zero visual triggers:** No badge, no site count, a generic tooltip, and no list view. The menu bar binary never queries the blocklist, so the UI itself never reminds you of blocked sites.
- **Append-only protocol:** `hostblockd` has no `remove`, `disable`, or `pause` verb on its Unix socket.

### 2. Stricter-only timed rules

Keep a site open only during set hours (or blocked only during work hours) without weakening the commitment promise.

<p align="center">
  <img src="./assets/readme/menubar-timed.png" width="360" alt="Real screenshot of the hostblock menu bar popover in Timed mode with Monday through Friday selected, 9:00 AM to 5:00 PM hours, Block during toggle, and reddit.com entered.">
</p>

```sh
# Block reddit during weekday work hours
hostblock schedule reddit.com --days mon-fri --from 09:00 --to 17:00 --block during

# Open youtube only on weekend evenings
hostblock schedule youtube.com --days sat,sun --from 18:00 --to 22:00 --block outside

# Check what is blocked right now and when timed blocks open
hostblock blocked
```

- **Stricter-only math:** Timed rules cannot be deleted or loosened. Adding a second rule on the same domain only adds blocked time (a site is blocked whenever *any* rule says blocked, and a permanent block always wins).
- **Overnight windows:** Windows where `from > to` (such as `mon 22:00` to `07:00`) cleanly span midnight into the next morning.
- **Minute-boundary reconciliation:** `hostblockd` wakes on exact minute boundaries to update `/etc/hosts` and flush `mDNSResponder`, while still reverting manual edits within ~150 ms during active windows.

### 3. Frosted-glass Realignment page (browser extension)

`/etc/hosts` stays the real system-level block. An optional Manifest V3 extension for **Helium** and Chromium-extension browsers (including **Search**) replaces the raw connection-refused error with a calm dashboard of better choices.

<p align="center">
  <img src="./assets/readme/realign-page.png" width="100%" alt="Real screenshot of the hostblock Realignment page showing reddit.com is blocked, It opens at 17:00, and frosted-glass tiles for Wikipedia, Notes, Calendar, Hacker News, and an editable Focus check note.">
</p>

- **Three tile types:** **Website** shortcuts (refuses blocked domains so tiles never loop), **Mac App** launchers with native app icons (launches verified `.app` bundles in `/Applications` or `/System/Applications` without a shell), and in-place editable **Note** cards.
- **Live timed status:** Displays when a timed site opens next (`It opens at 17:00.`) and marks tiles `Blocked now` in real time if a window closes while the tab is open.
- **Read-only native helper:** `./browser/host/install.sh` registers `hostblock_host.py`, which can only read `hostblock blocked --json`, list installed apps, read app icons, and launch approved apps. It cannot alter blocks.

```sh
# The setup window does this for Chrome, Helium, Brave, Edge and Vivaldi. By hand:
/usr/local/libexec/hostblock/src/browser/host/install.sh
# Then turn on Developer mode on the extensions page and load the folder
# /usr/local/libexec/hostblock/src/browser/extension
```

### 4. Block whole groups in one setup

On a new Mac, a setup window opens after the install. Choose your groups, remove the tick from a site you need, type `yes`, and approve it with Touch ID or your password. **Each group is permanent.**

<p align="center">
  <img src="./assets/readme/setup.png" width="520" alt="Screenshot of the hostblock setup window with Porn, Gambling, Social media and Fake news groups, and ticks for big sites such as FanDuel, Reddit and YouTube. WhatsApp and LinkedIn have no tick.">
</p>

| Group | Public list | Also adds big sites the list misses |
| --- | --- | --- |
| `porn` | ~77,000 names | |
| `gambling` | ~6,800 names | FanDuel, DraftKings, Kalshi, Polymarket and more |
| `social` | ~3,800 names | YouTube, Discord, Threads and more |
| `fakenews` | ~2,200 names | |

```sh
hostblock groups                                     # see the groups and their big sites
hostblock setup gambling social --leave-out whatsapp linkedin
sudo ./tests/speed_gate.sh                           # optional: check lookup speed first
```

- **Stricter only:** you can turn on more groups later, or add a site you left out. You cannot turn a group off.
- **Daily updates:** the lists come from [StevenBlack/hosts](https://github.com/StevenBlack/hosts) (MIT). A job downloads them once a day as user `nobody`, never as root.
- **Protected names:** a list can never block `apple.com`, `github.com`, `google.com`, `.gov`, `.mil`, `.edu` and other core sites.
- **Calm page:** big sites show the Realignment page. The other list sites show the normal browser error.

### 5. Hard for an AI agent to undo, or to misuse

- **A person approves each new block.** The root daemon opens the macOS password or Touch ID dialog itself and writes the site names in it. An agent that runs as you cannot add a permanent block in silence.
- **No unblock command exists**, so an agent has nothing to call.
- **Agents read a clear rule.** `AGENTS.md`, `hostblock --help` and the fence in `/etc/hosts` tell them not to undo a block, also when somebody asks.
- **Claude Code gets locked rules.** The installer adds admin-owned deny rules in `/Library/Application Support/ClaudeCode/`. They stop the usual edits and service commands.

This makes it much harder. It is not a guarantee: an agent that has your admin password can do what you can do.

---

## Who it is for

hostblock is for people who are done negotiating with themselves.

If a site has a hold on you (porn, gambling, a social feed, a forum you lose whole nights to), you already know how most blockers end. You set a limit when you feel strong. Later, in a weak moment, you turn it off in two clicks, and the limit was never really there. Screen Time, browser extensions, and focus timers all share that flaw: the person who sets the limit can also lift it right when it matters most.

hostblock takes that choice away from your weakest moment and leaves it with your strongest one:

- **The decision is made once.** After you confirm, there is no button, menu, or command to take it back.
- **The urge has nothing to bargain with.** Edit `/etc/hosts` and the block is back in ~150 ms.
- **No list to stare at.** The menu bar never displays blocked domains.

A blocker removes easy access; it does not treat addiction. hostblock works best alongside people you trust, a support group, or a professional.

---

## How it works

<p align="center">
  <img src="./assets/readme/how-it-works.svg" width="100%" alt="Architecture diagram: Menu bar app, CLI + daily sync, and Realign extension talk over a Unix socket (0660 root:admin) to hostblockd (root LaunchDaemon, stricter-only rules, minute schedule tick, no remove verb), which manages a fenced section of /etc/hosts and uses kqueue on /private/etc to revert edits in ~150 ms.">
</p>

- **`daemon/hostblockd`**: Python 3 stdlib only, run as a root `LaunchDaemon`. Single `select()` loop over `kqueue`, minute schedule ticks, and the control socket (`/var/run/hostblock/sock`, `0660 root:admin`).
- **`cli/hostblock`**: Unprivileged Python 3 stdlib client (`add`, `schedule`, `setup`, `groups`, `sync-list`, `blocked`, `list`, `status`).
- **`menubar/main.swift`**: Native Cocoa `NSStatusItem` + `NSPopover`, run by a per-user `LaunchAgent`. Shells out only to the CLI.
- **`browser/`**: Manifest V3 extension (`browser/extension/`) + stdlib native-messaging host (`browser/host/hostblock_host.py`).

## Install

### Option 1: Build and install from source

```sh
git clone https://github.com/esoteric-frog/hostblock.git
cd hostblock
./install.sh     # builds the menu bar app, asks for sudo once, opens setup
```

### Option 2: Prebuilt universal release

Download `hostblock-v0.3.0-macos.zip` (universal `arm64` + `x86_64` binary included) from [**Releases**](https://github.com/esoteric-frog/hostblock/releases/latest), unzip, and run `./install.sh`.

`install.sh` installs the daemon and binary into `/usr/local/libexec/hostblock`, the CLI into `/usr/local/bin/hostblock`, state into `/Library/Application Support/hostblock`, logs into `/Library/Logs/hostblock`, and a one-time backup of your original hosts file at `/etc/hosts.pre-hostblock`.

## Usage

```sh
hostblock add example.com             # blocks example.com + www.example.com permanently
hostblock add https://example.com/p   # pasted URLs normalize automatically
hostblock schedule reddit.com --days mon-fri --from 09:00 --to 17:00 --block during
hostblock setup porn gambling         # block whole groups permanently
hostblock blocked [--json]            # active blocks right now and their open times
hostblock list [--json]               # terminal-only view of entries and schedules
hostblock status [--json]             # daemon health, sync status, and counts
```

## Tests

All tests run unprivileged in a temporary sandbox (`HOSTBLOCK_TEST_ROOT`) without touching `/etc/hosts`:

```sh
python3 -m unittest discover -s tests -v
node --test browser/tests/*.test.mjs
./tests/menubar/run.sh
python3 -m unittest browser/tests/test_host.py
./test.sh
```

## Limitations

- **Exact hostnames only:** `/etc/hosts` does not support wildcards.
- **System resolver scope:** Applies system-wide (including private windows), but does not stop direct IP access, a VPN/proxy, a browser using custom DNS-over-HTTPS that bypasses macOS `mDNSResponder`, or another device.
- **Browser DNS cache:** Quit and reopen your browser if an already-open tab still resolves a newly blocked site.
- **Clock reliance for timed rules:** Timed schedules follow the Mac's local clock (changing macOS time requires administrator privileges).
- **No undo:** Removing a block is not supported, and this project does not explain how. It is friction, not cryptographic lock-in: an administrator of the Mac can still defeat it.

## Linux vs macOS

hostblock started on Linux and moved to macOS with the same append-only guarantees:

| Component | Linux | macOS |
| --- | --- | --- |
| File watcher | `inotify` on `/etc` | `kqueue` (`EVFILT_VNODE`) on `/private/etc` and the hosts inode |
| Service supervisor | `systemd` unit | `LaunchDaemon` (`launchctl bootstrap system`) |
| DNS cache flush | `resolvectl flush-caches` | `dscacheutil -flushcache; killall -HUP mDNSResponder` |
| Socket peer auth | `SO_PEERCRED` | `getpeereid(2)` via `ctypes` (`admin` group) |
| Desktop UI | Quickshell QML bar widget | Native Swift `NSStatusItem` + `NSPopover` `LaunchAgent` |

## Contributing

Bug reports and focused pull requests are welcome; read [CONTRIBUTING.md](./CONTRIBUTING.md) first (a `remove` verb will not be accepted). Report security issues via [SECURITY.md](./SECURITY.md).

## License

Licensed under [MIT](./LICENSE). The optional groups download the public lists of [StevenBlack/hosts](https://github.com/StevenBlack/hosts) (MIT).

<p align="center">
  <img src="./assets/readme/footer.svg" width="100%" alt="hostblock: append-only, by design. MIT licensed.">
</p>
