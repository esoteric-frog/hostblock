# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2026-12-30

### Added

- Setup window: opens on a new Mac. Choose groups (porn, gambling, social media, fake news), leave out big sites you need, lock them, and add the browser extension.
- `hostblock setup GROUP... [--leave-out SITE...]` and `hostblock groups`.
- A person must approve each new block in the macOS password or Touch ID dialog. The daemon asks, and names each site.
- Rules for AI agents: `AGENTS.md`, a notice in the hosts file, and locked Claude Code deny rules.
- Menu bar app: the panel closes by itself 2 seconds after the mouse leaves it. Typing or saving keeps it open.

### Changed

- `hostblock setup porn` replaces `hostblock autoblock`. A Mac with the old list on keeps it as the `porn` group.
- `hostblock add` takes at most 8 new sites at a time, so the approval can show each one.
- `hostblock status --json` has `groups` in place of `autoblock`.

### Security

- The daemon refuses a new block when its macOS approval rule is not installed.
- Any admin user process could send names straight to the automatic list and block any site for good. Only the list job may do that now.

### Fixed

- Menu bar app: a site that is already blocked now says "Already blocked", not "Blocked".
- Menu bar app: Cmd+V, Cmd+C, Cmd+X, Cmd+A and Cmd+Z now work in the address box.
- A long `hostblock add` no longer drops the names after the first 256 without a word.
- Lines you add after the hostblock section stay when its `# END hostblock` line is lost.

## [0.2.0] - 2026-12-17

### Added

- `hostblock autoblock`: permanent automatic adult-site list ([StevenBlack/hosts](https://github.com/StevenBlack/hosts) porn extension, ~77,000 site names) with a daily `nobody` update job (`hostblock sync-list`) and a protected domain set. Off until turned on.
- Timed rules: `hostblock schedule DOMAIN --days mon-fri --from 09:00 --to 17:00 --block during|outside`. Rules are stricter-only and permanent: there is no command to remove or loosen a rule.
- `hostblock blocked [--json]`: reports what is blocked right now and when each timed block opens.
- Menu bar app: **Always / Timed** mode switch with weekday picker, start/end times, and `Block during` / `Block outside` toggle.
- Realignment page (`browser/`): Helium and Chrome-compatible extension plus native helper that replaces blocked-site error pages with a customizable frosted-glass dashboard of website, Mac app, and note tiles.
- `tests/speed_gate.sh`: measures macOS resolver latency with 260,000 `/etc/hosts` entries before turning on `autoblock`.

### Changed

- `hostblock list --json` now outputs `{"entries": [...], "schedules": [...], "autoDomains": N}`.
- `hostblockd` holds a lock file so two daemon instances cannot run at once.

## [0.1.0] - 2026-10-28

### Added

- `hostblockd`: root LaunchDaemon (Python stdlib) that owns a fenced section of
  `/etc/hosts`, accepts only `add`, `list` and `status`, and restores the fence
  within about 150 ms of any edit, replace, truncate or delete (kqueue).
- `hostblock` CLI: `add`, `list`, `status` (and `status --json`).
- Menu bar app: plain shield, type a site, preview the exact `127.0.0.1` / `::1`
  lines, confirm. Never shows the blocklist.
- `test.sh`: sandboxed end-to-end test via `HOSTBLOCK_TEST_ROOT`, no root needed.
- `build.sh`, `install.sh`, `install-root.sh` and launchd plists.

[Unreleased]: https://github.com/esoteric-frog/hostblock/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/esoteric-frog/hostblock/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/esoteric-frog/hostblock/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/esoteric-frog/hostblock/releases/tag/v0.1.0
