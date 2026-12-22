# Installation

How to install logicxkit, what it needs from the machine, and how to point it at files that
are not in the repo.

---

## Table of Contents

- [Two ways to install](#two-ways-to-install)
- [What the machine must have](#what-the-machine-must-have)
- [Configuration](#configuration)
- [The two roots that live outside the repo](#the-two-roots-that-live-outside-the-repo)
- [What a green test run does and does not prove](#what-a-green-test-run-does-and-does-not-prove)
- [Adding a new environment variable](#adding-a-new-environment-variable)

---

## Two ways to install

**To use it**, install from PyPI. This gives you the `logicxkit` command:

```bash
pip install logicxkit
logicxkit logic project ~/Music/Logic/Song.logicx
```

**To work on it**, clone it and let `bin/run` build the venv:

```bash
git clone https://github.com/phierceweb/logicxkit.git
cd logicxkit
bin/run setup          # .venv + editable install + dev extra
bin/run pytest
bin/run lint
```

Do not create the venv by hand. `bin/run` is the entry point for every development task —
`setup | pytest | python | pip | ruff | lint | pw-guards | pw-doctor | pw-setup | logic | au` — and it sources a local `.env`
before running, so commands work without exported variables. `bin/run logic …` and
`logicxkit logic …` invoke the same CLI.

`bin/run setup rig` additionally installs the `rig` extra, which only `tests/rig` needs. Do not
add it to a normal setup: nothing in `src/` imports it, and the tests that use it self-skip
without a physical console's scene file.

## What the machine must have

- **macOS.** There is no Linux or Windows path, and one is not planned. The tools read and
  write Logic Pro's own file formats, the native helpers run through the `swift` toolchain, and
  `logic ocr` uses Apple Vision.
- **Python 3.12 or newer.** `bin/run setup` builds the venv with `python3.12`; set
  `PYTHON=python3.13` (or any 3.12+) to choose another interpreter.
- **Logic Pro**, to confirm anything. A file that opens is not proof a write was correct — see
  [EVIDENCE.md](EVIDENCE.md).
- **A Swift toolchain**, optionally. Without `swiftc` or `swift` on `PATH`, `au` falls back to the static
  parameter tables, and `logic ocr` and the `--band` and `--ref` rules of `strip-silence` are
  unavailable. Everything else works. Each Swift helper is compiled on first use into
  `logicxkit-swift/` under the temp directory and the binary reused until the script or the
  compiler changes; without `swiftc` it runs JIT through `swift`. On a cold or hung toolchain the
  first use can wait up to six minutes before the command's own timeout applies. A build removes the
  script's builds no run has used for a week.

## Configuration

Every setting is an environment variable, every one is optional, and every one has a working
default. Copy `.env.example` to `.env` and edit what you need; `bin/run` sources it.

Treat `.env.example` as the authoritative list — it carries each variable's default and the
consequence of leaving it unset. Do not maintain a second copy of that list here or in the
README; two lists drift.

The variables fall into five groups:

- **Where Logic keeps its own files.** `LOGICXKIT_AUDIO_MUSIC_APPS`, `LOGICXKIT_STRIP_ROOT`,
  `LOGICXKIT_LOGIC_PREFS` and `LOGICXKIT_LOGIC_APP`. Defaults point at Logic's real locations.
  Override them to read from a staged copy instead of the live library. `LOGICXKIT_STRIP_ROOT`
  is also the base for a strip spec's relative paths and where `logic diff --library` looks.
- **Where your rig's specs and reference files live.** These point outside the repo (see below).
- **The write notice.** `LOGICXKIT_NO_NOTICE=1` silences the line a write by a command that is not
  CONFIRMED prints (`docs/EVIDENCE.md` says which those are), and the line a read of a project
  saved before Logic 11.2 prints.
- **Test behaviour.** Most usefully `LOGICXKIT_REQUIRE_GOLDENS=1`, which turns a missing
  golden into a failure instead of a skip (`=public` fails only on keys the public corpus
  should supply, which is what CI runs), `LOGICXKIT_GOLDENS=owner`, which prefers the
  owner's file where both corpora have a key, and `LOGICXKIT_CLEAN_CLONE_SUBRUN=1`, which skips the
  test that runs the suite again in a fresh clone (CI sets it: its job is that clone).
- **Logging.** `LOG_FILE` names a JSON-lines file that records every run at debug; `LOG_LEVEL`
  sets the console's level (INFO when unset); `LOG_TRACEBACK_LOCALS=1` shows each frame's local
  variables in a console traceback, secrets included (left out when unset; the log file is
  unchanged). All three are pw-foundation's and read at the CLI boundary only.

## The two roots that live outside the repo

The public corpus — Logic's own saves of a blank project, one change per save — is in the
clone, under `tests/corpus/`, named by neutral key in `tests/goldens/manifest.json` with the
facts a test may assert. Nothing has to be fetched for its goldens to run. The two roots below
do not ship, and cannot: each is Logic-authored or vendor-authored material that is not ours
to redistribute.

**The owner's corpus** (`LOGICXKIT_RESOURCES`) — controlled saves cut from real sessions,
project templates, finished mixes and a channel-strip library snapshot. It cannot ship. The
goldens read it through an untracked manifest beside it, so no test names a real song; a key
both corpora have resolves to the public file first (`LOGICXKIT_GOLDENS=owner` flips that).
[`resources/README.md`](../resources/README.md) describes its shape and how the controlled
saves are made.

**The data root** (`LOGICXKIT_DATA`) — optional. The package carries Logic's own record templates
and native plug-in donors (`src/logicxkit/data`, regenerated from the public corpus by
`bin/regen_data.py`), the native plug-ins' parameter tables and the translation maps; a data root
adds third-party donor records and AU parameter tables dumped from installed plugins. Where both
hold a file of one name the package's wins, so a checkout runs what an installed copy runs, and
`logic donors` into the root leaves the plug-ins the package ships. A checkout's default root is
`resources/data`; an installed copy has none, so `logic donors` refuses to harvest until
`LOGICXKIT_DATA` names a folder (or `--library` does) — a third-party plug-in needs its donor
harvested before `add-plugin` can place it.
[`resources/data/README.md`](../resources/data/README.md) says how to regenerate each part
(`logic donors`, `logic recdiff`, and `auprobe.swift list` for the AU tables).

**Your rig's specs** — the real chain, preset and mapping specs. No variable points at them:
they are files you hand to `build`, `chains` and `apply-template --map`. Keep them in a private
repo so they are versioned and backed up. Do not put real paths, names or values in
`config/example-*.json`: those are the neutral defaults a stranger gets.

`LOGICXKIT_RIG_CONFIG` is test-only despite the name: `tests/rig` reads
`<root>/x32/preflight.json` for one console-preflight golden and skips without it.

## What a green test run does and does not prove

Tests that read the owner's Logic files skip when those files are absent, and they are absent
on every machine but the owner's. **A green suite proves the synthetic layer and the public
goldens**; the keys only the owner's corpus has skip everywhere else.

Every run ends with a line naming how much actually ran:

```
goldens: 220 of 264 keys found; missing: add-section-logic, add-tempo-logic, aux-inst-out,
chains-logic, chains-mine, changes-base, controlbar-saves, div-48-logic (+36 more)
```

Read that line before trusting a run. Set `LOGICXKIT_REQUIRE_GOLDENS=1` to make a missing
golden fail instead of skip. CI runs with `=public`, so a public golden may not skip there while
the keys only the owner's corpus has still do — a green check is not a substitute for a run on
a machine that has those files.

## Adding a new environment variable

1. Read it through `utils/env.py`, never `os.environ` directly — the helpers apply the
   default and the `~` expansion consistently.
2. Give it a working default. A variable that must be set to make the tool run is a bug.
3. Document it in `.env.example`, in the group it belongs to, with its default and what
   happens when it is absent. That file is the canonical list.
4. If it points at something outside the repo, say so in the section above and explain why
   the target cannot ship.
