# logicxkit.au — Audio Unit preset/state decoder

Decodes 3rd-party plugin settings wherever they live: standalone preset files
(`.ffp`, `.aupreset`) and the AU states **embedded in `.cst` channel strips,
`.pst` settings and `.logicx` ProjectData** — the layer `logicxkit.logic` reports as
"preset name only". Everything here reads, except the in-place FabFilter state
writer (`services/austate_write.py`) the `logic` plug-in writers go through.

macOS only: the AU host loads the plugins you actually have installed, through
Audio Unit APIs and a `swift` toolchain. The static paths below parse files and
need neither.

## The two decode paths

1. **AU host (preferred)** — `src/logicxkit/native/auprobe.swift` instantiates
   the installed Audio Unit headless, restores the state via
   `kAudioUnitProperty_ClassInfo`, and dumps every parameter: real name, unit,
   min/max/default, current value, and the plugin's own display string
   (`ParameterStringFromValue` — "2.00:1", "101.62 Hz", "24 dB/oct"). Works for
   any AU that instantiates headless; needs the Swift toolchain (compiled
   on first use, no manual build step).
2. **Static tables** — parse the file/blob directly and name values via the
   AU parameter tables under the data root (`LOGICXKIT_DATA`), one
   `au/<Manu>_<Subtype>.json` per plugin, generated from the installed AUs via
   `auprobe list`; regenerate on plugin updates. The tables are vendor-authored
   data and are not shipped — `resources/data/README.md` says how to make them.
   Used when the host is unavailable (`--no-host`) or the AU is denylisted.

Per-state ladder in `au strip`: **NDSP** → the `juce` JUCE decoders ·
**Waves** → static XPst · **sonible**, **TR5** → their own states · everything else → AU host,
falling back to an iZotope state read from the file, then to tables.

## Format intelligence (verified against real files)

- **FabFilter `.ffp`** — 4CC magic (`FC2p`, `FQ4p`, `FPMb`, `FPLr`, …) + u32 LE
  version + u32 LE count + count × float32 LE. **Param position i == AU
  parameter id i** for the same plugin, so one table names both families.
- **`.aupreset` / embedded ClassInfo plists** — identity fourccs
  (`type`/`subtype`/`manufacturer`) + preset `name` + state. Classic plugins
  (Pro-C 2, Pro-MB, iZotope, Ampeg) use the AU-standard `data` key: 12B header
  (8 reserved + u32 BE pair count) + (u32 BE id, f32 BE value) pairs. Newer
  FabFilter (Pro-Q 4) uses a `FabFilterPluginState` blob in the `.ffp` layout
  (`FFBS`, a version, 600 float32 LE values by parameter id, then a trailer
  with the preset name); band n is the 23 values from id 23(n−1), 24 bands
  (`data/translate/FabF_FQ4p.json` names them). Pro-C 3 keeps its state the
  same way: `FFBS`, version 1, 100 float32 LE values, value i the parameter id
  i (100 of 100 against the host at its defaults and on a random state,
  2026-11-27), then a trailer: `FC3p`, u32 3, u32 0, i32 -1, u32 1, a
  length-prefixed string, u32 0, and `CuSV` with one custom value,
  `_PerTrackIndex` = `-1`. The string is the track's name in a Logic save
  (`Audio 2`, `Audio 1`; `proc3-defaults-13-0-logic`) and `Pro-C` from a bare
  host; Logic rewrites it to the slot's own track when it saves
  (`proc3-other-track-ours-resave-13-0-logic`). Pro-Q 4's trailer names its
  track in the same place. A fresh Pro-C 3's 100 values in Logic are its
  parameter table's defaults.
- **iZotope** (Neutron 5 and its Transient Shaper, Nectar 4, Ozone 11 and its
  Imager, and their siblings) — the `data` blob is not pairs: a 16-byte header
  of four u32 LE words — the product's own word (Neutron 5 and its Transient
  Shaper `0x0080fb83`, Nectar 4 `0x006884fc`, Ozone 11 and its Imager
  `0x00688ade`), a version, the length of everything after the third word
  (the stream plus 4), the inflated length — over zlib-compressed JSON of
  typed values in real units, under
  `DSP State/Value/DSP Elements/Value/<Module>/Value/<Parameter>`
  (`services/izotope.py`). The module chain is `Element Chain` (Neutron,
  Nectar) or `ElementChain` (Ozone): `Extra Bytes` is base64 of the names in
  order, each behind a u32 LE length, on `ElementChain` behind one byte more
  (0 on every one seen); a fresh Neutron 5's is the one byte `0xdb`
  (`neutron-base`). A module is on when its switch, `<Module>/Bypass`
  (Neutron, Ozone) or `<Module>/BYPASS` (Nectar), is false and, where the state
  keeps a chain, it is in the chain; Nectar 4's `Compressor 1` reads not
  bypassed and is in no chain. A state that keeps no chain is read as every
  element that holds a setting, in the document's order, meters included. Neutron 5's
  chain calls its EQ `Hybrid Dynamic EQ`, the element `Dynamic EQ`. Every
  iZotope state in the owner's sessions shows these. Read, not
  written.
- **Writing a FabFilter state in place** (`services/austate_write.py`) — the
  record's XML plist holds the state as base64 `<data>`, wrapped at 68
  characters with a tab per line. A value is patched into the decoded blob (a
  pair's float32 BE by id for Pro-C 2 and Pro-MB, a float32 LE by id in the
  FFBS blob for Pro-Q 4 and Pro-C 3) and re-encoded into the same span, the whitespace
  kept, so the XML's length word and every byte around it stay as Logic wrote
  them.
- **A state against the plug-in's own reading** (`services/state_check.py`) —
  the values by id from the pairs or the FFBS blob, against what the host
  reports after restoring that state. Pro-C 2 reports all 46 and Pro-Q 4 all
  600 as decoded (`write-proc`, `translate-proq`); Pro-Q 4 keeps a band's
  frequency in its range and its shape among its shapes (1e6 Hz came back
  14.8727, shape 99 came back 9), Pro-C 2 reports a pair past its range as
  written. Pro-C 3 reports all 100 (`proc3-defaults-13-0-logic` and each
  re-saved write). `chains --verify` reads third-party slots this way.
- **Pro-C 3 will not take a Pro-C 2 state from a host** (2026-11-27). A
  ClassInfo restore of anything tagged Pro-C 2 is refused (-10851): the pairs
  plist, the same with the subtype rewritten, Pro-C 2's `.ffp` bytes as the
  blob. An FFBS with an `FC3p` trailer loads, by position, so Pro-C 2's id 4
  lands on Pro-C 3's ratio. Neither AU migration property is implemented
  (-10879). FabFilter's own conversion sits behind the plug-in's window, so
  the Pro-C 2 to Pro-C 3 carry is a measured map
  (`logic/services/translate/successor.py`).
- **Waves `Waves_XPst`** — binary head + `<PresetChunkXMLTree>` XML whose
  `RealWorld` parameter text is positional real-unit values (`*` = unset).
  WaveShell AUs crash headless (objc class collision), so XPst is the only
  Waves path.
- **sonible `jucePluginState`** — protobuf, no published schema. Decoded via a
  schema-less wire walk (`services/sonible.py`): message 3 = the parameter
  block, values legible but keyed by field number, not name (the AU crashes
  headless, so no name source). smart:comp 2's and smart:gate's fields are
  named in real units by their translation maps (`data/translate/Soni_*.json`),
  matched to Logic's Controls view one slider move at a time; other sonible
  plug-ins stay unnamed. The big trailing field is learned/NN state, summarized.
- **TR5 Suite** — the AU exposes only 16 shallow params; the real state is a
  JUCE ValueTree whose binary `Chain` prop holds a plain `<Session>` XML:
  A/B/C/D snapshots, module GUIDs + bypass, and every module parameter as
  named attributes (`services/tr5.py` decodes it, incl. the source preset path).
  TR5 Stealth Limiter, a single-module component (`Ikmm/T532`), keeps the same
  `<Session>` as plain XML in `jucePluginState` itself, one `<Module>` per
  snapshot, its 28-byte `data` holding none of it (`decode_tr5_module`, the
  owner's sessions); `au strip` prints the current snapshot.
- **Kemper `.rigpack` / `.presetpack`** — bare SQLite, but only store-catalog
  stubs (descriptions/branding), no rig payloads; rigs land in the normal
  library DBs on import. Not worth tooling.

## Usage

```bash
bin/run au preset "~/Library/Audio/Presets/FabFilter/Pro-C 2/Drum Bus.aupreset"
bin/run au strip  "…/Channel Strip Settings/Track/<library>/Drums/Kick In.cst"
bin/run au strip  "…/Song.logicx"          # every 3rd-party state, per mixer channel
bin/run au params aumf FQ4p FabF           # live parameter table (needs swift)
bin/run au tables                          # list the tables in the data root
# --all shows unchanged params too; --json for structured output; --no-host forces static
```

## Latency

`src/logicxkit/native/aulatency.swift <type> <subtype> <manu> [sampleRate]` reports an
installed AU's `kAudioUnitProperty_LatencySamples` after initialisation at that rate — the
figure a host compensates for, so what a player feels while monitoring. Run it with `swift`
directly; there is no CLI wrapper.

## Denylist

`Soni` (sonible) and `ksWV` (Waves) crash when instantiated without a UI host —
`is_headless_safe()` routes them to the static paths. Extend the set in
`services/host.py` if another AU takes the process down.
