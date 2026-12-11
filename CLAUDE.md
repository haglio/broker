# broker — Project-Specific Instructions

Shared rules are in the global `~/.claude/CLAUDE.md`. This file contains only broker-specific overrides.

## Test commands

Unit tests (run freely, no permission needed):
```bash
.venv/Scripts/python.exe -m pytest
```

No integration tests currently.

## Architecture

- Serial broker: bridges MFP (virtual COM port) ↔ OSR2 (its USB serial adapter, found by
  what it is on whichever socket it is plugged into, never by a COM name)
- Auto-mode state machine: parses OSR2 serial output, publishes to Genau via UDP
- Idle monitor: warns after configurable idle timeout, blocks Windows shutdown when device is on
- Tray UI: PySide6 tray icon (`osr2_broker/tray.py`), dark-themed via shared_ui, which supervises and auto-restarts the broker
- Peer watch (`osr2_broker/peer_watch.py`): the tray also keeps Evolver up, and
  Evolver keeps the tray up. Evolver had no supervisor at all and stayed down
  until the next sign-in; this hands it the scheduled task by way of the tray,
  and covers the case where that task has been switched off. Every 15 min each
  looks for the other's single-instance mutex and starts it if it is gone.
  Nothing is ever killed. A tray **Quit** leaves a stand-down marker under
  LOCALAPPDATA that Evolver honors (`app_support.peer_watch`); every other way
  the tray dies leaves none and is undone.

The monitor runs on a dedicated daemon thread with its own Win32 message pump (ShutdownGuard). The broker's serial forwarding runs on separate daemon threads. Main thread manages the session retry loop.

## Judging a branch before it lands

Every worktree carries `launch_preview_branch.vbs` (tracked, rendered from its
spec in `pyproject.toml`). Double-clicking it runs that worktree's tray in place
of the production one, on the production checkout's venv and config,
and that tray runs the worktree's broker in place of the production one: a tray
replaces any broker another checkout started, which each broker records in
`broker_checkout.txt` in the state directory. The production tray is ended as the
preview starts, and started again when the preview is quit, or on its own an
hour later (`osr2_broker/branch_session.py`), and it takes the production broker
back the same way. That shape is the user's choice (2026-09-28), the same one
Evolver's preview has. Never launch the preview yourself.

Never start a broker yourself either, not even on a scratch config with ports
that do not exist: a missing virtual port makes it fall back to the machine's
one broker-side com0com port, which is the production broker's, and once running
it wears the broker's process name, so no tool an agent may use can stop it
(2026-10-11: one sat waiting on a scratch port until the user said to end it).
`tests/test_launch_smoke.py` checks the launch path without starting anything.

## Config

`osr2_broker_config.json` — flat JSON, one dataclass. State files are derived from `state_dir` (currently shared with fun_time's state directory).

## Relationship to fun_time

No Python import dependency. Communication is file-based IPC (the Broker's state, activity timestamps, command files) + process management via PowerShell. The fun_time orchestrator detects and starts the broker as a sibling project.

Because it cannot import this package, it reads `broker_contract.json` beside the launcher for the names its process management needs: the label the processes wear, this package's directory, the two module paths, the tray launcher. `osr2_broker/contract.py` derives them from the package and writes that file (`python -m osr2_broker.contract`); `tests/test_contract.py` fails on a copy that no longer matches, which is what a rename here used to break silently over there.

## Test fixtures must be fabricated, never copied from the real library

Every fixture value that stands in for library data — a video title, a filename,
a performer or studio name, prompt text — must be **invented**. Never paste a
real one out of the media library to make a test feel realistic.

This is not a style note. It is the single thing that has actually leaked private
data into these repos: an agent writing a test reached for a real filename or
performer name because it was handy, and it rode into a public commit. Nothing in
the app's *design* pulls library text into source — the library lives outside
every repo, read at runtime through the git-ignored overlays — so this habit is
the only remaining path for a real name to get committed, and the only thing
stopping it is you following this rule.

Do not lean on the sanitize guard to catch it. `app_support.sanitize` fails
the suite when a **known** blocked term appears in the tracked tree, but a brand-
new performer name it has never seen passes every check and lands. The guard is a
backstop for names already known; it cannot see the next one.

So fabricate fully. Use `Jane Doe`, `Example Studio`, `video one`, the
`alpha`/`beta`/`gamma` action placeholders the committed `content.example.json`
already uses. The near miss that still counts: taking a real filename and
changing a character or two — it is still that clip, still that performer. Make
it up from scratch, don't lightly edit a real one.

## Landing — GitHub merge queue, not local ff-merge

This repo is public at `github.com/haglio/broker` with a merge-queue ruleset on
`main`, so the global "ff-merge into the primary checkout under
`.git/agent-merge.lock`" flow does NOT apply here:

- **Land through a pull request.** From your worktree: commit, `git fetch origin
  && git rebase origin/main`, `git push -u origin <branch>`, then
  `gh pr create --fill`. Auto-merge arms itself; the queue rebases your PR onto
  `main`, runs the required check, and merges it when green. Don't ff-merge into
  the primary checkout, don't push `main` directly, and never force-push `main`.
- **The `.git/agent-merge.lock` is retired here** — the GitHub queue serializes.
- **The production updater moves the primary checkout; never pull it or install
  into its venv yourself.** `main` advances only on origin (via the queue), and
  app_support's production updater brings the primary checkout and its venv up
  to it, the libraries it pins first, as soon as nothing of his runs from it;
  every launcher here does the same just before it starts the broker's tray. The
  tray never closes, so once the updater is waiting for it and the OSR2 is off,
  it stops the broker and starts again through its launcher
  (`osr2_broker.tray`, app_support's `UpdateWatch`), which brings the checkout
  up first. So a change reaches the Broker within minutes of shipping, at the
  first moment the OSR2 is off, and worktrees update with `git rebase origin/main`.
- **`glossary.json` lists the things on this app's screen and their words, and `tests/test_glossary.py` holds the code to it.** A noun for a drawn thing is a row there before it is a word in the code; a rename moves the old word from the row's `code_today` to its `retired`.
- **A red required check** (`.github/workflows/merge-gate.yml`) can't land.

Everything else in the global CLAUDE.md — work in a worktree, green tests before
you push, clean handoff — still applies.
