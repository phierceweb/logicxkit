# logicxkit.logic — build Logic channel strips from JSON

A small, self-contained tool that builds Logic Pro **channel strip settings**
(`.cst`) for Logic's *native* **Channel EQ** and **Compressor** from a
human-readable JSON spec — and decodes existing strips back into that JSON.

`config/example-strips.json` is the neutral shape of that spec.

## Why it's template-based (and what it can't do)

A `.cst` is a proprietary binary file. Three layers:

1. **Binary header** (`OCuA` magic) — fader, pan, I/O bus, channel name. Not documented.
2. **Plugin-slot table** — which plugins load in which slots. Not documented.
3. **Plugin state** — for Logic native plugins, stored in `GAMETSPP` float blocks. **This is what we
   read/write.**

You **cannot** synthesise layers 1–2 from nothing without serious reverse
engineering. So this tool never builds a strip from scratch. Instead you point
it at a **template** `.cst` that already has the plugin chain you want (made
once, by hand, in Logic), and it clones the template and rewrites the EQ and
Compressor float blocks. The chain, routing, and fader come from the template;
only EQ/Comp *values* are yours to set.

### Support matrix

| Plugin | Status |
|---|---|
| Channel EQ | ✅ full — 8 bands + master gain. Verified against factory presets + round-trip. |
| Compressor | ✅ full — threshold…auto-release, all 9 circuit models. Verified. |
| Enveloper | ⚠️ **pass-through only** — copied untouched from the template. Its byte layout isn't reliably verifiable from factory presets (they store relative/empty deltas), so it is deliberately not parameterised. Set it by hand in the template. |
| Everything else | left exactly as the template has it. |

## The `GAMETSPP` format (reference)

```
offset  bytes  meaning
-12       4    uint32 LE — total chunk size (== 24 + n*4, plus any trailer)
 -8       4    uint32 LE — version (always 1)
 -4       4    uint32 LE — n_floats          <- the real parameter count
  0       8    "GAMETSPP" tag
  8       4    uint32 LE — plugin TYPE ID    <- NOT a size
 12       …    little-endian float32 array (the parameters)
```

⚠️ The word after the tag is a **plugin type id**, not a byte size: Channel EQ 236,
Compressor 154, Enveloper 157, Gain 183, Adaptive Limiter 193, Limiter 199. Deriving the
float count from it over-reports every block (a 13-float Limiter reads as 49) and runs past
the chunk into the next slot. Use the count at `-4`.

Plugin identity is read from the ASCII plugin name that precedes the chunk — the last
meaningful token before the 12-byte pre-header. Whole-token matching matters: a substring
test makes `Gain` match `Auto Gain`.

**Channel EQ** — 8 bands × 4 floats, then `float[32]` = master gain (dB).
Band order: `hpf, low_shelf, peak1, peak2, peak3, peak4, high_shelf, lpf`.
Each band is `[Q, enable, freq_Hz, gain_dB]`; for `hpf`/`lpf` the 4th float is
the filter **slope** and `enable` toggles the filter.
The block holds 52 floats from class v3 on; a class v2 strip holds 51, the same layout without
the trailing float (a v2 strip aligned against v3 and v5 blocks agrees at every index 0–50).
`chains` copies a v2 source's 51 floats positionally and keeps the donor's last one, reporting
it as an older layout, not a mismatch.

**Compressor** — `float[1]`=threshold dB, `[2]`=ratio, `[3]`=attack ms,
`[4]`=release ms, `[5]`=makeup gain dB, `[6]`=knee, `[7]`=peak/RMS,
`[8]`=auto-gain, `[9]`=output distortion, `[10]`=circuit type,
`[11]`=limiter threshold, `[12]`=limiter, `[13]`=auto-release.
Circuit types: `Platinum 0, ClassicVCA 1, VintageVCA 2, VintageFET 3,
VintageOpto 4, FET 5, StudioFET 6, StudioVCA 7, StudioOpto 8`.

### The output plug-ins — Linear Phase EQ, Multipressor, Adaptive Limiter, Limiter (measured 2026-09-16)

Type ids 243, 194, 193, 199; class v5 blocks of 52, 62, 10 and 13 floats at payload offset 184
(`master-*` goldens). Inserted on the Stereo Out they take the same records as on a track — the
two differ only in the mono/stereo fields and the per-instance id — and the Stereo Out's Linear
Phase EQ and Limiter inserts also wrote two records of the `Inst 1` channel (owner 8; not
understood). The plug-in whose window was edited last holds an expanded record (468 → 708 bytes
for the EQ) carrying a second copy of its block; it shrinks back when another plug-in is edited.

Measured float indices, one slider step per save (`services/mixer/output_params.py`):

| plug-in | index | parameter |
|---|---|---|
| Linear Phase EQ | 1 | Low Cut on/off; bands of four `[enable, freq_hz, gain_db, q]` from index 1 in the Channel EQ band order |
| | 18, 19, 20 | Peak 3 frequency (Hz), gain (dB), Q |
| Multipressor | 25 | Band 2 crossover 1/2 (Hz) |
| | 41, 42, 43 | Band 1 compressor threshold (dB), ratio, make-up (dB) |
| Adaptive Limiter | 2, 3, 5, 6 | Gain (dB), Out Ceiling (dB), Lookahead (ms), Remove DC (1/0) |
| Limiter | 1, 2, 4, 5 | Gain (dB), Lookahead (ms), Release (ms), Output Level (dB) |

The plug-in window's Controls view lists every parameter in the plug-in's own order; the float
order is not that order one for one ("Parameter tables from the Controls view", below).

### Gotchas learned from reading real strips

1. **Double blocks.** When Logic re-saves a strip, each EQ/Compressor slot is
   written as **two consecutive GAMETSPP blocks** of identical size, not one.
   The user-parameter floats are identical in both copies; they differ only in
   ~3 trailing internal floats (instance/meter state). The copy reads as
   `Unknown` because its plugin-name label sits outside `identify_plugin`'s
   220-byte window. **`build_strip` handles this**: it patches the identified
   block *and* every immediately-following same-size copy (writing only the
   user-param region, so each copy's trailing internal floats survive). Without
   this you get the classic "my edits didn't take / every strip sounds the same"
   symptom — Logic loads the stale copy. The slot writers do the same through
   `insert.state_blocks` (`add-plugin --set`, `chains`, the float overrides),
   and `project` reports the copy as part of its block, not as another plug-in.
   Projects carry the pairs too: across the real saves on hand most are equal in the user
   region and a few differ.
2. **Donor routing comes along.** The un-patched header layer carries the
   donor's fader, pan, output bus, and sends — cloning a whole `template` strip
   applies those too, not just the plugins (a strip cloned from `OH L.cst`
   routes to the Cym bus). **Fix: use `graft`** (below) to take routing from the
   real target channel and only the *chain* from the donor.
3. **AU/3rd-party state doesn't decode here — use `logicxkit au`.** FabFilter,
   iZotope, sonible, etc. store their state as an AU ClassInfo blob, not a
   GAMETSPP float array; this module recovers **plugin identity, chain position,
   and preset name** only. **Neural DSP** decodes via the `neural` command
   (below); for everything else `logicxkit au strip <file>` loads the embedded
   state into the installed AU headless and dumps real named values — see
   `src/logicxkit/au/README.md`.

## Applying plugins to a project — the format reference

Everything needed to add a working plugin to a Logic channel. Each rule below is what a real
Logic-written file does, and several are counter-intuitive.

**Where the measurements come from.** Every offset, count, flag and dated confirmation below was
measured against *controlled saves*: one project saved repeatedly in Logic with a single
deliberate change per save, so a diff between two consecutive saves isolates the bytes that
change. Those saves are Logic-authored project files and are not redistributable, so they are
not part of this repository — `resources/README.md` describes how the set is laid out and named
if you want to build your own.

### The record container

`.cst` and `ProjectData` share one grammar: a flat stream of self-describing records.

```
+0   4  tag            stored REVERSED — the channel tag's bytes are OCuA, and it READS "AuCO"
+4   2  class version  bumps when Logic upgrades the file (see "File formats" below)
+14  2  owner          which channel this record belongs to
+18  2  key            the record's role within that channel
+28  4  payload size   next record starts at pos + 36 + size
```

A `.cst` starts with the channel record at offset 0. `ProjectData` has a **24-byte file header**
first, and a total at **0x10 == filesize - 24** that must be rewritten after any length change.
There is no offset table, record count or checksum anywhere, which is what makes writing into
a project possible at all.

#### File formats

The file header starts `23 47 c0 ab`, and its u16 at **+4** names the format. Record classes
move with it (every file on hand, 2026-09-29; the classes are each record's own `+4`):

| header word | saved by | `ivnE` | `OCuA` | `UCuA` | `karT` | `gnoS` | `gRuA` |
|---|---|---|---|---|---|---|---|
| 2513 | Logic 12.3.1 | 12 | 7 | 5 | 6 | 8 | 3 |
| 2512 | an earlier Logic 12 | 12 | 7 | 5 | 6 | 6 | 3 |
| 2511 | Logic 11.2 | 12 | 6 | 4 | 5 | 6 | 2 |
| 2509, 2510 | before 11.2 | 11 | 6 | 2, 3 | 5 | 5, 6 | 2 |

Logic 12.4 (6707) writes 2513 too, with the same classes (`names-non-ascii-logic`, 2026-09-30;
it holds no `gRuA`). Its re-saves of the copies the writers made (2026-10-01) had the record list of Logic 12.3.1's, tag for tag;
the one kept here is `midi-write-resave-logic-12-4` (`tests/goldens/test_logic_12_4.py`).
Where the two differ outside the per-save ids and stamps, 12.4 kept what was written: an
un-named instrument track keeps its object name (`Inst 1`) where 12.3.1 wrote the preset's
(`Untitled`, with `Untitled.aupreset` at the instrument slot's `+14`). An audio file skipped as
missing on load comes back with the byte after its `LFUA` magic cleared — past the UTF-16 name, so
the offset moves with the name's length (`audio_regions.file_present`; three names of three lengths
in `regions-c04-crossfade-split-logic`, a Logic 13.0 save); with the file in place the record is ours
byte for byte.

Every offset in this document is measured on 2513, and the writers take nothing else unless a
command's capability row names another format (`formats`: 2514 on the rows that carry it)
(`project_copy.stale_alternatives`, before a project is copied: an alternative of an earlier format is
left as it is when a current one sits beside it, as Logic keeps such bundles; a bundle with no
current alternative is refused). A Logic 11.2 project
(2511) reads — its object types and channel trailer are below — and no writer takes it: its
instrument channels sit sparse at fixed owners (the count record says 256; one song holds
`Inst 1`–`8` and `Inst 256`), and an instrument add's insert-and-shift, measured on Logic 12's
dense block, moved `Inst 8` to `Inst 9` there. Logic 12.4's save of that copy kept the new
track and left the moved one without a channel; its own conversion of the song keeps it
(`logic-11-2-inst-logic`, 2026-10-01).

Keys: **0-2 sends**, then the **plugin slots** from the project's slot base — 2 with up to one send
anywhere in the project, 3 with two, 4 with three (Logic re-keys every channel when a send pushes
it, and each channel record carries the base at +28; measured 2026-09-12) — and higher keys
per-channel properties (the `.cst` reference sits at a key that moves with the Logic build — 9, 10,
12 and 13 all occur, so never hardcode it). Gaps are normal; Logic writes sparse keys itself.

### The parameter chunk

```
-12  4  total size (== 24 + n*4, plus any trailer)
 -8  4  version (1)
 -4  4  n_floats          <- the REAL parameter count
  0  8  "GAMETSPP"
 +8  4  plugin TYPE ID    <- NOT a size
+12  …  float32 * n
```

⚠️ The word after the tag is a **type id**, not a byte size. Deriving a count from it
over-reports every block (a 13-float Limiter reads as 49) and runs past the chunk.

| id | plugin | | id | plugin |
|---|---|---|---|---|
| 147 | Tape Delay | | 199 | Limiter |
| 154 | Compressor | | 236 | Channel EQ |
| 157 | Enveloper | | 287 | ChromaVerb |
| 179 | Noise Gate | | 320 | Mastering Assistant |
| 183 | Gain | | 248 | Delay Designer |

### Mono vs stereo — seven fields, not one

A plugin instance carries its **own** width; Logic does not derive it from the channel, and its
own files contain channel/slot disagreements. Cloning a mono donor onto a stereo bus gives a
mono plugin on a stereo path.

- **Channel** width: `OCuA` payload **+123** — a literal channel count (1 mono, 2 stereo).
- **Slot** width: `+84`, `+118`, `+119` channel counts · `+81` a per-plugin **config index** ·
  `+116..117` the **plugin-variant id**, selecting the mono or stereo *build* · `+156` (`+157`)
  one byte per input bus, main then side chain.

Rebase the variant id rather than incrementing it: `new = old - old_cfg + new_cfg`. The config index
is **not** always the channel count — Gain's stereo index is 3, as are SilverVerb's, EnVerb's, Delay
Designer's, ChromaVerb's, Stereo Delay's, Sample Delay's, AutoFilter's and the Modulation group's;
Space Designer's is 9 and Quantec Room Simulator's 10. The
three counts are the plug-in's output, input and output: 1, 1, 1 mono, 2, 2, 2 stereo, 2, 1, 2 for a
Mono → Stereo build, and 1, 0, 1 or
2, 0, 2 for an instrument (`instrument-es-m-logic`, `instrument-es2-logic`). Rotor Cabinet and EVOC 20
Filterbank have no mono build: on a mono chain Logic 13.0's slot menu offers them Mono → Stereo only,
and only in the chain's last slot, and the record counts 2, 1, 2 under the mono config index, the
mono variant id and a mono main bus (Rotor Cabinet 1, 1122, `+156` 1 in
`monochain-rotor-last-13-0-logic`; EVOC 20 Filterbank 1, 1075, 1 in `stockfx-dist-mono`), which
`set_slot_format` writes for a mono chain. Fuzz-Wah and Spectral Gate are offered Mono only there,
in the last slot and in an empty slot ahead of mono effects, and are two-build plug-ins like the
rest: index 1, counts 1, 1, 1, variants 406 and 616 (`monochain-fuzzwah-last-13-0-logic`,
`monochain-fuzzwah-slot4-13-0-logic`, `monochain-spectralgate-last-13-0-logic`). Logic 13.0.1 re-saved
each of the four as `add-plugin` writes it in the last slot of that chain with every record outside the
per-save ones unchanged, slot and channel records included (`monochain-fuzzwah-mono-ours-resave-13-0-1-logic`,
`monochain-spectralgate-mono-*`, `monochain-rotor-turn-*`, `monochain-evoc-turn-*`, 2026-12-14;
`tests/goldens/test_chain_builds_resaved.py`). Leave `+82`/`+83` (bus
counts) alone, and only follow `+157` to `+156` when the two already agreed, or you destroy a
legitimately mono side chain on a stereo compressor.

**A mono audio channel turns stereo at its first Mono → Stereo plug-in.** The channel record's
width is its chain's output. Every audio channel of Logic's saves that is fed mono (`+86` 0) and
holds one of Logic's plug-ins counting 2, 1, 2 reads stereo (`+78` 215,
`+123` 2), and Logic's own effects ahead of the first such slot are mono
(`stockfx-dist-mono`, `monochain-rotor-last-13-0-logic`, `proc3-other-track-ours-resave-13-0-logic`;
`tests/goldens/test_chain_turn.py`). Logic also keeps a stereo record (2, 2, 2) of Fuzz-Wah or Rotor
Cabinet after a mono chain, a chain its menu does not make, and reads that channel stereo: Logic
12.3.1's re-save of a stereo Fuzz-Wah this tool had added after
a mono chain, the channel left mono, changed two bytes of the channel record: `+78` 211 → 215 and
`+123` 1 → 2 (2026-09-23, on `addplugin-fuzzwah-mono-mine`, kept as Logic 13.0's re-save of it, `addplugin-fuzzwah-mono-logic-13-0`), and Logic
13.0 re-saved a stereo Rotor Cabinet in that place as written
(`monochain-fuzzwah-to-rotor-ours-resave-13-0-logic`, 2026-12-13); a stereo Spectral Gate there is
read the same way, unmeasured. So
`chain_width.width_at` gives one of Logic's effects the mono build at or ahead of that slot,
`validate` faults no mono effect there, and `channel_width.follow_chain` writes those two bytes
when an add brings the channel's first such plug-in, and turns them back when the last one is
taken out and only Logic's mono effects are left: Logic 13.0's own removal of the kept Fuzz-Wah,
and a Limiter chosen in its slot, left the channel 211, 0, 1 (`monochain-fuzzwah-removed-13-0-logic`,
`monochain-fuzzwah-to-limiter-13-0-logic`, 2026-12-13). A Mono → Stereo plug-in
ahead of one of Logic's mono effects is refused: Logic's menu lists none there
(`monochain-fuzzwah-slot4-13-0-logic`). A third-party
record's counts are not read (Logic's saves carry some that disagree with the chain they sit in):
a third-party donor goes by the channel's width, an effect put past a third-party plug-in is mono
only where one of Logic's mono effects after that plug-in and ahead of the turn says the chain is,
and a channel a third-party plug-in is left on keeps its width through a removal.

`logic width PROJECT` prints every channel's width; `--out DIR --stereo 'Aux 13' --mono 'Aux 1'`
writes a copy through `widen_channels`, which moves the channel's three width bytes, sets
an aux's input word and re-stamps each effect slot on it; an instrument channel keeps its input byte and its
instrument, which stay the instrument's own. **Confirmed 2026-09-08:** two drum-MIDI auxes made stereo on both
templates came back from Logic's re-save with the channels and their slots still stereo.

### Side chains

The source a plug-in's Side Chain menu selects is two bytes of its own slot record: payload
`+144` the kind — 0 with none set, `0x40` an audio channel, `0x41` an input, `0x45` a bus — and
`+145` the channel's zero-based number. A Compressor on Audio 2 pointed at Bus 1, Bus 2 and
Audio 1, one save each, changed that word and nothing else in the project (the `sidechain-*`
goldens, 2026-09-22); a Noise Gate and Pro-C 2 pointed at Bus 1 carry the same word at the same
place, so it is Logic's, not the plug-in's. Over the owner's mixes the slots read as audio
channels and buses that way, and one as an input. The word names the channel by number, so
`sidechain.carry` moves a slot between projects by its source's *name* — the bound track's or
aux return's, else the mixer label — and clears it, reported, when the destination has no such
channel. A Noise Gate written with `add-plugin --side-chain 'Bus 2'` opened in Logic with Bus 2 in
its header and re-saved as written (`sidechain-ours-resave-logic-13-0`). The menu showed the two
buses as "Bus 1 (Drums)" and "Bus 2 (Cymbals)"; the file holds
no such names (its aux returns are unnamed `Aux 1`/`Aux 2`), so the tools name a bus by the aux
track it feeds or fall back to `Bus N`.

### Settings across plug-ins

A family's vocabulary (`services/translate.VOCABULARY`: a compressor's threshold dB, ratio,
attack ms, release ms, knee dB, make-up dB, mix %, auto release, auto gain, look-ahead ms, input
and output gain dB) and one map per plug-in under `data/translate/` say how each plug-in stores
each item. Pro-C 2 keeps threshold, knee and side-chain level in dB as stored, its gains at 36 dB
per unit with -1 silent, mix x100, and ratio, attack and release normalized on curves — sampled
through the AU host at 41 points each (2026-09-22): ratio 0.6 is 4:1, attack 0.4 is 16 ms,
release 0.4 is 198 ms. Logic's Compressor is its measured table; its knee runs 0..1 with no dB
scale, so a knee crosses as dB/72 and the report says approximate. A -> B goes through the
vocabulary; what B lacks is reported, never guessed. Logic keeps a Compressor's values on grids
— threshold, make-up and the gains in 0.5 dB, ratio and knee in 0.1, mix in 0.5 % — and rounds
a written value to them on load (a 3.06:1 / 2.999 dB / 0.083 knee came back 3.1 / 3.0 / 0.1,
`translate-ours-resave-logic-13-0`), so the map rounds first. Attack and release, and the Noise
Gate's attack, hold and release, sit on their knobs' own positions rather than a uniform grid
(10.72 ms came back 10.5 and 40 came back 41; 115 ms came back 110 and 400 back 390; a gate
release of 350 came back 351), so those are written as read and Logic settles them on load;
measuring each knob's positions would make the write exact.

sonible's smart:gate and smart:comp 2 keep their values in the `jucePluginState` protobuf's
message 3, in real units — dB, ms, Hz, % — one field per parameter; the AU state's id/value
pairs beside it never change and are not read. Matched to Logic's Controls view row by row after
every slider moved 500 units (`sonible-*`, 2026-09-22: 42 of 45 changed fields on smart:comp 2
and 16 of 18 on smart:gate by value). smart:comp 2's two stages sit 16 fields apart (Threshold 1
at 3.17, Threshold 2 at 3.33; the ratios 3.12 and 3.28 are the pair left, placed by that
layout); only stage 1 crosses to a Compressor. smart:gate's threshold and tolerance are
percentages against its learned profile, so only its attack, hold and release cross to a Noise
Gate, and the report says why the rest do not.

iZotope's Neutron 5 keeps its state as a 16-byte header (magic `0x0080fb83`, a version, the
length of everything after the third word, and the plain length) over zlib-compressed JSON of typed values
(`au/services/izotope`), every parameter in real units under
`DSP State/Value/DSP Elements/Value/<Module>/Value/<Parameter>`. It carries three families, so
it has three maps (`iZtp_ZNN5-compressor`, `-gate`, `-eq`) and `settings` prints a line per
family: a Dynamics element's band 0 (threshold dB, ratio, attack and release ms, knee, gain,
mix %), the first of the two not bypassed, with a note when both are, and then the native a
`replace-plugin --translate` makes from it goes in bypassed; the Gate Expander's band
0 (threshold — its Open — attack and release in ms, hold in seconds, hysteresis — its Close — a
positive amount where the vocabulary's is negative); the Dynamic EQ's twelve bands, a band's
Enable its existence, a band with its dynamics on flagged and its static curve crossed. Its
thirteen shapes, in the popup's order, cross as bells (Proportional Q, Bell, Band Shelf), low
shelves (Analog, Baxandall, Vintage), high shelves (the same three), high cuts (Flat and
Resonant Lowpass) and low cuts (Flat and Resonant Highpass). Its ratio expander, its punch,
its side-chain filters and bands 1 and 2 stay its own; the state is read, not written.
Logic-confirmed 2026-09-23 (`neutron-*`): a fresh instance's Controls view dialled — the C1
rows are Dynamics 0, the G1 rows the Gate Expander, EQ Main B1-B3 the Dynamic EQ — read back
as dialled through the three maps, and each family carried into a Compressor, a Noise Gate
and a Channel EQ, Logic showing the plans.

Nectar 4 keeps the same document. Its module chain is the element `Element Chain` (the names
behind u32 lengths) and its switch is `<Module>/BYPASS`; a module is on when it is in the chain and
not switched off — `Compressor 1` is switched on and in no chain (`translate-nectar-13-0-1-logic`). Three
maps read it: `iZtp_NctZ-compressor` (`Compressor 0`: Threshold, Ratio, Attack, Release, Gain as
make-up, `WET_MIX` as mix, `Auto Gain Compensation`), `iZtp_NctZ-eq-0` and `-eq-1` (`EQ 0`,
`EQ 1`: 24 bands each, laid out as Neutron 5's Dynamic EQ, with the module's `WET_MIX`). The
sixteen `Shape` indexes, as the AU host lists the plug-in's value strings, are Bell, Proportional
Q, Vintage Bell, Band Shelf, Analog / Resonant / Vintage Low Shelf, Analog / Resonant / Vintage
High Shelf, Flat / Resonant Lowpass, Flat / Resonant Highpass, Baxandall Bass, Baxandall Treble;
the host's index matched the state's on the owner's sessions' instances it was asked
for (2026-12-19). Nectar 4's Controls view lists the same sixteen in its Shape popup, in that order, and a
band set there is saved as that index (`translate-nectar-13-0-1-logic`, Logic 13.0.1, 2026-12-21). Channel EQ has no mix, so an EQ
mix under 100 % is reported and the bands go in at full strength. A plug-in carrying several
families (Neutron 5, Nectar 4) becomes its natives in the order its chain runs them; a state with
no chain (a fresh Neutron 5's `0xdb`) keeps eq, gate, compressor, multiband.

A limiter's vocabulary is its gain, ceiling, release and lookahead. TR5 Stealth Limiter keeps
nothing in its 28-byte `data`: its `jucePluginState` is plain XML, `<Session CurrentPreset
CurrentSnapshot>` over four `<Slot Bypass Model SnapshotID>`, each one `<Module>` whose attributes
are the settings (`InputGainL`/`R` and `OutputLevelL`/`R` in dB, `Mode`, `Oversampling` and the
rest; `au/services/tr5.decode_tr5_module`). Its map reads the current snapshot's `InputGainL` as
gain and `OutputLevelL` as ceiling, and reports a right that differs. Ozone 11's Maximizer is the
iZotope module `Maximizer`: `Gain` and `Margin` in dB, the AU's own table naming them `MAX: Input
Gain` (0..20) and `MAX: Output Level` (-20..0); `Margin` is the Output Level: the Controls view showed `MAX: Output
Level` -0.30 on a `Margin` of -0.3 (`translate-ozone-13-0-1-logic`, Logic 13.0.1, 2026-12-21). Every instance in the
owner's sessions reads that way (2026-12-19). Logic's Limiter (type 199) is its measured table:
Gain -20..20 and Output Level -10..1 dB in 0.1 steps, Release from 2 ms, Lookahead 0..10 ms.
Neither source has a release or a lookahead to give, so the Limiter keeps its own; Ozone 11's
other modules that are on are named as not carried. Logic 13.0.1 re-saved a Limiter made this way from
each, and one `settings --set` wrote, with every record as written but the Klopfgeist `+80` and the opened slot's `+150`, and the Controls view at the carried
values (`translate-*-limiter-ours-resave-13-0-1-logic`, `translate-limiter-settings-ours-resave-13-0-1-logic`, 2026-12-21).

An EQ crosses as bands. Pro-Q 4 keeps its state in `FabFilterPluginState`, the `.ffp` layout
(`FFBS`, a version, 600 values by parameter id, then a trailer with the preset name): a band is
23 values from id 23(n-1) — Used, Enabled, frequency as log2 Hz, gain in dB, Q normalized on a
log curve (0.025 at 0, 1.0 at 0.5, 40 at 1), shape (Bell, Low Shelf, Low Cut, High Shelf, High
Cut, Notch, Band Pass, Tilt Shelf, Flat Tilt, All Pass), slope (0..96 dB/oct, brickwall), stereo
placement, the dynamics — read off the AU host, 2026-09-22. Channel EQ has one slot per shape
(Low Cut, Low Shelf, Peak 1-4, High Shelf, High Cut) in its measured table, so a Pro-Q 4's bands
land by shape, bells by rising frequency, and a fifth bell, a notch or a tilt is reported; the
cut slopes and the dynamics are not carried, and a shelf's or cut's Q is marked approximate
between two filter designs. Logic-confirmed 2026-09-22 (`translate-proq-*`): nine bands dialled
on a Pro-Q 4 read as its window showed them, and the Channel EQ written from them came back
from Logic's re-save with every float as written but the frequencies and one Q, which sit on
its knobs' own positions (250.01 Hz to 250, Q 2.43 to 2.50); gains step 0.1 dB.

**Writing a FabFilter state** (`services/translate/translate_write`, `au/services/austate_write`):
the record's XML plist holds the state as base64 `<data>` elements (wrapped at 68 characters, a
tab per line), so a value is patched into the decoded blob — a pair's float32 by id for Pro-C 2
and Pro-MB, a float32 LE by id in the FFBS blob for Pro-Q 4 — and the blob re-encoded into the
same span, base64 characters replaced in place and the whitespace kept; the record, the XML
length word in front of it (u32 LE at xml − 4, the text plus its newline) and every field after
it stay as Logic wrote them. A map item's `min`/`max` clamps a write with a note, and one of
Logic's own is held to its measured slider's ends the same way. Logic-confirmed
2026-09-23 (`write-*`): three items written into a Pro-C 2 in place, and a Compressor carried
into a Pro-C 2, came back from Logic's re-save shown as written; a normalized curve item
(attack, release) lands between the sampled points (10.5 ms shown as 10.49, 110 as 109.8). A
Channel EQ's seven live slots went into a Pro-Q 4's first seven bands (the off low shelf left
out, its cuts at 12 dB/oct for want of the table's slope), band 8 Unused, every value shown as
written; a band without a slope of its own gets 12 dB/oct — `None` in the slope list means
brickwall.

A multiband compressor crosses as bands by frequency range (`services/translate/translate_mb`).
Pro-MB's state is 151 id/value pairs: a band is 22 from id 22(n-1) — state (0 disabled, 1 enabled,
2 unused), low and high crossover as log2 Hz (4.907 = 30 Hz, 14.873 = 30 kHz), slopes, dynamics
mode (0 compress, 1 expand), threshold normalized on a sampled curve (-90 dB at 0, -48 at 0.2,
0 at 1), range ±30 dB (the limit on the gain change; negative is downward), ratio normalized
(1:1 at 0, 4:1 at 0.6, 100:1 at 1), attack and release as percentages of a program-dependent
time, knee dB, lookahead ms, level dB — read off the AU host, 2026-09-23; mix ×100, input and
output level 36 dB per unit with -1 silent. Multipressor holds four bands between three
crossovers in its measured table, each a compressor and a downward expander, `Band N Monitor`
its on/off. Across the two the spectrum is segmented into at most the target's count of bands
(a stretch no band covers is a band turned off, a stretch under two thirds of an octave joins
its neighbour, past the count the narrowest merges with a note); Pro-MB's expand mode lands in
the expander, its range and percentage times are reported, and the other way a band's expander
beside its compressor is reported and Pro-MB's range set to its widest (-30 dB). Logic-confirmed
2026-09-23 (`mb-*`): three bands dialled on a Pro-MB read as its window showed; the Multipressor
written from them came back with thresholds, make-up, lookahead, output and the off band as
written and its ratios and top crossover on its knobs' positions (4.0 shown as 3.675, 4000 Hz as
3900 — where the writer now puts them itself, `slider.snap`); that re-save carried back into a
Pro-MB read as written, its crossovers from 30 Hz.

**A plug-in into its successor** (`services/translate/successor.py`, `data/translate/successor-*.json`).
The vocabulary carries twelve of Pro-C 2's 46 parameters, so Pro-C 2 into Pro-C 3 goes by a map of its
own: Pro-C 2's id/value pairs become all 100 of Pro-C 3's values, 31 of them the same-named parameter
at another id (Ratio is id 2 in Pro-C 2 and id 4 in Pro-C 3, where id 2 is Auto Threshold), the eight
styles by name (Clean 0→0, Classic 1→8, Opto 2→9, Vocal 3→10, Mastering 4→11, Bus 5→12, Punch 6→3,
Pumping 7→13). The map's `evidence` names the
measurement behind each: one signal rendered through both plug-ins in the AU host, the difference read
against Pro-C 2's output. Logic addresses a third-party lane by parameter id, so a lane left on its
number after the swap would drive another parameter; the lanes move by the same table, an indexed
parameter's points re-read onto the index of the same name. In Logic 13.0's re-saves of ten such
writes each Pro-C 3 state is byte for byte the write and every lane is where the table put it
(`proc3-swap-*-ours-resave-13-0-logic`, 2026-12-05). Two things Logic does around a lane show there:
it adds one 52-byte `vEuA` record per lane it finds, keyed by the lane's parameter index
(`proc3-swap-lanes-table-ours-resave-13-0-logic`: keys 0, 22, 34, 44, 94, 95), and
it drops the ones whose lanes are gone (`proc3-from-compressor-ours-resave-13-0-logic`: keys 0 and 13
out, 1 and 9 in). The writers leave those records as the input had them.

### Per-instance ids — measure, never assume

Two instances of the same plugin differ in a few trailer bytes carrying a per-instance id.
**Their absolute position is plugin-specific**: Channel EQ (432 B payload) uses 414, 415,
420-427, while Enveloper (248 B) uses 228-231, 236-243. Applying one plugin's offsets to another
overwrites live parameter data — that is what makes a project fail to open.

Counted from the payload's end they share one window: the last 20 bytes but the final four.
Across every Logic-written `ProjectData` under `resources/` and `in/` (2026-09-21), the pairs
of same-plugin, same-length instances that agree everywhere else differ only at −20..−5, never
in the last four — Channel EQ, Compressor, Enveloper, Gain, Auto-Align 2, Neural DSP, FabFilter
and Waves among them. Other pairs are identical outright, so Logic itself sometimes saves
two instances with one id. The window is **not** always an id: a quarter of all slots carry
zeros or parameter floats there, which is why the bytes are still measured, not assumed.

**Where the id sits when a Compare copy follows it.** On most slots the state starts at `+172` and the
u32 at `+152` is its length; the id (16 bytes, a version-1 uuid) follows the state, and the u32 after the id
counts the bytes left in the record. That is 0 on a slot with no Compare copy, which puts the id in
the window above, and the copy's length on a slot that holds one; the copy is often the state's size,
not always. The original's three effects and the double's in `dup-compare-13-0-1-logic` show both. On
some slots `+152` does not measure the state (a Sampler's among them); the id, where there is one, is
then in the window above.

`instance_offsets()` derives them by diffing real instances of that exact plugin; with fewer
than two available it returns nothing and the clone is copied verbatim. `transplant.id_offsets`
diffs only inside the window, so two instances saved with different settings are not mistaken
for an id; `transplant` uses it only when one source is fanned out onto several channels. A
one-to-one move copies the id with the slot, which is what apply-template's chains op relies
on to converge and what Logic re-saved byte for byte.

### The slot key range grows with the longest chain

One key layout serves every channel of a project: sends from 0, slots from the base, then
**two keys** that hold the non-slot satellites (the 200-byte recording record at reference −2
or −1, the 68-byte aux record at −1), the `.cst` reference, an empty key, and the two
keyed-archive records at reference +2 and +3 (`slots.archive_index`). In the blank-born
public saves, which carry no reference, the archives sit two and three keys past the reference's
place, with one key between it and the last slot the mixer shows (below; an `Inst` channel's
instrument not counted, `instrument-fx-chromaglow-logic-13-0-1`), or one past the last MIDI effect where
that is higher (`instrument-fx-three-midi-logic-13-0-1`); Logic's own appends on
Audio 1 (`master-track-*`) moved the archives of every channel up one key per plug-in. The
headroom depends on the project's origin, and **Logic sets it on every
save**: its re-save of a fan-out that shortened every chain moved the references from 13 to
11 (`transplant-fanout-logic`), and its re-save of a copy left at 10 moved them to 13 with no
chain change (`songb-drums-to-midi-logic`). That re-layout drops what lands past the channel
records' flag words: a write that grew a project by three keys instead of its six came
back with every channel's second archive gone (2026-09-21). The two kinds of project keep two different
places, split by whether a channel holds a record at the reference's key (`slots.carries_reference`): with a
saved strip or a loaded patch there, Logic's saves hold the lowest record of the reference's block two keys past the
last slot shown (`strip-reference-chains-resave-logic`, `chains-ours-resave-13-0-logic`; more below); with none,
every public Logic save at the count keeps one key between the last slot shown and the reference, an instrument not
counted, or puts the reference one past its last MIDI effect where that is higher. So `key_range.growth` moves the
range as many keys as the slots shown rise in either kind, and `grow_range` moves every channel satellite from
reference −2 up by what it returns (a plug-in slot there stays) — in every
`insert_slots` caller, `add-plugin`, `chains` and `transplant` alike, since Logic's re-save of a three-slot chain
written under a reference two keys up moved the reference and every channel's archives one key and grew the
channel records' flag words (`strip-reference-chains-resave-logic`, 2026-11-04) — and `property_key_base`
reads the reference's place from the archive pair when no channel names a strip, or from one
archive alone: a new instrument channel carries only its second (`tracks-instrument-logic`,
`addtrack-inst-stereo-logic`), which Logic's own New Software Instrument Track keyed at slot
base + shown slots + 4 at four layouts (`addtrack-inst-shown-{3,4,5}-logic`,
`addtrack-inst-base-3-logic`). With no archive either, the place is **slot base + shown slots
+ 1** (channel record `+28` and `+30`): 340 of the public corpus's 340 Logic saves that carry
an archive and no record at that key fit it (2026-10-03). The saves that do not are this tool's own writes,
which Logic re-lays on its next save (an archive written at 13 came back at 8,
`addtrack-inst-stereo-*`), and projects with a reference at the base, a strip's or a loaded
patch's (192 bytes: `patch-built-loaded-logic`, the Session Player saves, a project made from
a MIDI file), which keep one key more (every public Logic save that carries one). Read across
those saves, a reference's place follows the slots shown and not the highest slot key: where the
mixer shows what the chains need and no channel holds a MIDI effect, the lowest record of the
reference's block — a record under it, or the reference — sits two keys past the last slot shown,
also where an `Inst` channel's chain is the highest, its instrument counted, which leaves three keys
from the highest slot key where the others leave four (`midi-import-resave-logic`,
`midi-nested-import-logic`; `tests/goldens/test_reference_place.py`). `key_range.growth` moves the
block as far as the slots shown rise, so a chain grown on any channel of those saves leaves it there
(the same test). With a MIDI effect as well it keeps the input's distance from the highest slot key,
an instrument counted: one save carries both (`drummer-20-acoustic-13-0-logic`), and no rule is read
from one.

**The range comes down with the longest chain.** Logic's save of a removal lowers what its save
of an insert raises. `addplugin-remove-mine` was written with the range where the removal found
it — ten slots shown, seventeen flag words on the keyed channel records, the archives at keys 15
and 16 — and came back from Logic 12.3.1 with nine shown, sixteen flag words and the archives at
14 and 15, byte for byte (`addplugin-remove-logic`; 12.4's re-save agrees). Logic 13.0 made the
same move on a 13.0 save (`remove-plugin-ours-resave-13-0-logic`), and after a whole chain went
it took the shown slots from 9 to 2 and the archives from 14/15 to 7/8
(`clear-slots-ours-resave-13-0-logic`). A keyed channel record carries the reference's place + 4
flag words on each of these saves. `key_range.settle_range` makes the move after
`remove-plugin` and `clear-slots`, where `docs/commands.md` says: the shown-slot word to what the
chains left need (`shown.chains_need`; never over 15 — `stockfx-dist-mono-13-0` holds fifteen
effects on one channel and shows fifteen), every channel's satellites from two keys under the
reference down by as many keys, and those channels' flag words trimmed to match
(`keyflags.trim_key_flags`). Logic's save of a replacement, a removal and an insert, ended the
range where it began: written without the move it sat a key too high (`addplugin-replace-mine`,
eighteen flag words), and Logic lowered it (`addplugin-replace-logic`, seventeen).

**The two archives are the channel's Smart Controls**: the first an `NSMutableDictionary` of
knob number → `NSMutableArray` of `MAPlugInParameterMapping`, each naming the plug-in it
reads by **slot index** (`slot`) and parameter (`parameterIndex_1`), and an instrument by
`kGInstIDKey` (ES2 104, Klopfgeist 76); the second holds the layout name (`contentTagLayoutName`:
"Automatic-Modern Synth 8 Single Row" with its knob labels and `IdentityIndexLookup` on Logic's own
instrument inserts, `instrument-es2-logic`, 11 mappings). An instrument this tool inserts gets the
layout "Automatic" and no mappings, which Logic keeps (`instrument-write-es2-logic`); where the
mapping list comes from is not decoded. Logic 13.0's re-save of a 12.3.1 blank gave Klopfgeist six
mappings and the named layout (`tracks-two-audio-13-0-logic`). Payload `+16` is the bplist's size, the bplist from
`+20`, then a 16-byte tail. A plug-in moved to another slot without its mappings made Logic
reset the channel to an unused stub on load (2026-09-21); `smart_controls.shift_mapping_slots`
moves them with the slots, and Logic re-saved that archive byte for byte
(kept as Logic 13.0's re-save of it, `addplugin-mid-logic-13-0`). A slot's payload `+76` u16 is a per-plug-in token Logic recomputes
on load (the same value for the same plug-in on two channels of one save; the owner's
library donor's stale value came back as 0, the packaged donor's unchanged). The other field
Logic may rewrite on a new slot is its preset label
at payload `+14`: a third-party donor saved with an empty label came back reading `Untitled`
on one re-save (`addplugin-front-logic`) and empty on another (`transplant-fanout-logic`).

**Channel record `+30`** is the number of insert slots the mixer shows — the longest chain
plus one empty slot, highest slot key − base + 2; on an instrument channel the instrument's slot
does not count, so highest key − base + 1 (2 with one audio effect after the instrument, 3 with two:
2026-11-04, kept as Logic 13.0.1's saves of them, `instrument-fx-two-midi-one-audio-logic-13-0-1` and
`instrument-fx-two-midi-two-audio-resave-logic-13-0-1`; the second put a written 4 back to 3 and dropped the archive the extra key had moved) — one
value on every channel record of the
project, the 201-byte stubs included (5 on a tracked song whose longest chain is 4; 6, 7 and 9
on the `master-track-*` saves as Audio 1 grew to slot 5, 6 and 8). Logic recomputes it on
save too (5 → 3 on the shortened fan-out, a stale 2 → 5 on the drums-to-midi copy, 2 → 6 on
`slider-midpoints-raw`'s five slots); `shown.show_slots` raises it to what the new chain needs — `insert_slots`
calls it for every chain it writes — which is what makes the
reproduced append match Logic's channel record byte for byte. It is one of six u16 words every
channel record of a project carries alike — `+28` the slot base, `+30`, and `+34 +36 +38 +42`,
unnamed — on all 467 corpus saves and the owner's; Logic's re-save rewrote a fresh record that
disagreed (`addtrack-fresh-*`), so a fresh channel takes them from the project, not its template.
The channel-count record copies the two at `+60` (the base) and `+61` (the shown slots), one byte each:
on all 861 public Logic saves `+61` equals it (`test_shown_mirror.py`,
2026-11-13), and Logic 13.0's re-save of a chain written past the shown slots set it where the
writer had left it (`transplant`, `chains`, `apply-template`), so `show_slots` writes `+61` too
(`channel_alloc.project_words`).

### Parameter tables from the Controls view (2026-09-22)

A plug-in window's Controls view lists every parameter in Logic's order — rows of label,
display value and slider — but the float block is not that list: the Compressor's 27 rows
hold popups with no slider (Peak/RMS, Circuit Type, Side Chain Detection), divider gaps, and
floats the rows skip, so "float = row + 1" holds only up to the first popup. What pins a
table is one save at defaults and one after **every** slider row was moved one unit (and
every checkbox pressed): each changed float then matches its row by value — 25 of 25 on the
Dynamics group, none left to order. The tables live in `data/logic/params-<type>.json`
(`services/mixer/plugin_params`); popup rows stay unmapped until measured another way, and a
parameter whose display is not its float carries `"evidence": "order"` — its row, not a value
match, and only when one row and one float were left (a wider leftover is a guess and stays
unmapped). A value match is unique only when no other moved row showed the same step: two
rows at "0.0 dB → 0.1 dB" are told apart by their order, so they carry `"evidence": "order"`
too. Coded saves (`effectcheck-<name>-*`, `instrument-params-vintage-graphic-eq-*`, 2026-10-06:
each plug-in alone on the instrument base, its pair, then coded saves for the rows the pair left
or placed by order) decide those rows; where one word alone carries a row's code, that word is
the row's, whatever a same-step twin had claimed. So the Vintage Graphic EQ's bands sit at
2 (8.0K) to 10 (31) — one slider unit moves the word 0.2 and shows 0.1 dB below 0 dB, 0.133 dB
above, so a measured `curve` reads the word (below) — and Volume at 16;
16.0K, Phase and Output Mode are unmapped. Vintage Console EQ's Mid Gain is word 2, Low Gain 4
and Volume 15, High Gain unmapped; Channel EQ's EQ Scale Shift is 49, Oversampling unmapped;
Multipressor's Band 1 Solo is 57, Band 2 Solo unmapped; Tru-Tape Delay's Time is unmapped.
Confirmed where they stood: Vintage Tube EQ's Mid-Range EQ Low Freq, Flanger's Rate, Vocal
Transformer's Grain Size. Rows a mono channel never shows (Chorus's and Modulation Delay's
D-Mode, Scanner Vibrato's Stereo Phase) show on a stereo audio strip; one-row saves there name
them (`stereofx-*`: D-Mode word 0 and 100 shown 0 and 1, scale 0.01; Stereo Phase −10 shown Free). Repeated labels take their section
header or nearest `Band N` as a prefix; in an instrument's view with no header between the
copies, the numbered first word of the unique row above each (Ultrabeat's `Env2 Attack X1`,
`Lfo1 Mode`), else a number (`Filter Decay (2)`). Measured so far (`stockfx-dynamics*`, `stockfx-eq-*`,
`stockfx-dr-*`): Compressor 14 of 27 rows, DeEsser 2 4/7, Expander 7/9, Adaptive Limiter 6/9,
Channel EQ 38/47, Linear Phase EQ 37/46, Single Band EQ 2/4, Vintage Console EQ 13/15,
Vintage Graphic EQ 14/16, Vintage Tube EQ 18/23, Multipressor 54/59, Enveloper 7/7, Tru-Tape
Delay 7/9, Delay Designer 5/28 (the taps are not in the float block), Space Designer 30/88
(nor are the envelope handles' displayed values), Echo 4/7, ChromaVerb 51/62, SilverVerb 12/12,
EnVerb 14/14, Tape Delay 13/21, Stereo Delay 12/31, Match EQ 9/24, Noise Gate 11/13
(`stockfx-dr2-*`), Quantec Room Simulator 10/21, Sample Delay 3/4 (`stockfx-dr3-*`; Logic's
own Sample Delay is type 259 and sits under Apple's AUSampleDelay in the menu's search),
Chorus 4/4, Ensemble 14/14, Flanger 5/5, Microphaser 3/4, Modulation Delay 15/18, Phaser
15/18, Ringshifter 20/30, Scanner Vibrato 4/5, Spreader 4/4, Tremolo 6/7 (`stockfx-mod-*`),
Bitcrusher 5/6, Clip Distortion 10/10, Distortion 4/4, Distortion II 6/7, Overdrive 4/4, Phase
Distortion 7/7, AutoFilter 25/30 (LFO Rate in Hz; with Beat Sync on, Logic's synced reading of
its word is unmeasured), EVOC 20 Filterbank 35/61, Fuzz-Wah 13/17, Spectral Gate
11/11, Rotor Cabinet 5/14 (`stockfx-dist-*`), Amp Designer 13/25, Bass Amp Designer 27/46,
Pedalboard 8/63 (its 2001 floats hold every pedal's parameters), Pitch Correction 7/36, Pitch
Shifter 4/8, Vocal Transformer 7/10, Exciter 3/4, SubBass 9/9 (`stockfx-amp-*`; Denoiser and
Speech Enhancer are no longer in Logic 12.3.1's menu), Direction Mixer 3/4, Stereo Spread 5/5,
Level Meter 1/8, Loudness Meter 1/7, MultiMeter 9/20, Tuner 2/4, Gain 2/6, Test Oscillator
7/13 (`stockfx-util-*`; BPM Counter and Correlation Meter have no slider to move, and Down
Mixer no row on an audio track). BPM Counter's never-opened mono record carries two parameter
blocks (440 B) against its stereo one's single block (316 B), so the library files both. The
multi-FX carry pattern data — Step FX 29019 floats, Remix FX 4102, Beat Breaker 452, Phat FX
245 — and one slider moves many of them, so their tables hold what matched by value: Beat
Breaker 14 of 174 rows, Step FX 49/276, Remix FX 7/54, Phat FX 16/76 (`stockfx-mfx-*`; Remix FX's seven and
Beat Breaker's Repeat 3 matched words that are not the parameters and do not read a moved value — the 13.0.1
Controls reads below);
Binaural Post-Processing has no slider, and I/O's row the OCR never read. A save
made after a plug-in's window was opened and a parameter moved carries its record with a
second `GAMETSPP` block appended (the compare state), so the `-spots` and `-mono` saves' edited
records are longer than the `-defaults` save's.

Logic 12.4 saved each of those bundles again without opening a plug-in (2026-10-04, saves not kept here): every slot keeps its
length and its block type, so the tables' offsets hold. Bit
0x10 of a slot payload's `+151` is set while the plug-in's window has been open and cleared in
those saves. Past that byte seven plug-ins differ. Five values Logic restated: Pedalboard's
five macro values (0.001 to 0), ChromaVerb's Freeze (1 to 0) and Damping Low Shelf Ratio (1.01
to 1.0), Tuner's Reference (440.1 to 440.0) and Output Mute (1 to 0). Space Designer's `+198`
went from 3 to 5, and Remix FX, Beat Breaker and one third-party slot changed bytes no table
names. The Controls views were not read again under 12.4, so whether a restated value is 12.4's
slider grid or a reset on load is not known.

**A block type is not always one plug-in.** The word after `GAMETSPP` is shared by Tape Delay
and Echo (147), by Pedalboard and its 35 stompboxes (273) and by Phaser and Microphaser
(152); what tells them apart
is the slot's variant id at `+116`, a per-plug-in base plus the config index at `+81`. The
base is the same for the mono and stereo builds and, over 429 goldens, the same in every Logic
version that writes it (class v2/v3 records carry none). `slot_width.plugin_variant` reads it,
`plugin_names.PLUGIN_VARIANTS` names the shared types' members, a table names its `variant`
(`plugin_params.table_for`) and a donor of a shared type files as `<type>v<variant>-v<ver>`.
Bases seen: Chorus 94, Flanger 147 (type 146), Tape Delay 200, Echo 216, Stereo Delay 232,
SilverVerb 249, Phaser 283, Microphaser 336, Compressor 389, Fuzz-Wah 405, Expander 421,
Enveloper 437, Klopfgeist 453, Pitch Shifter 454, Ensemble 486, AutoFilter 517, Bitcrusher 534,
Distortion 550, Overdrive 566, EnVerb 582, Spectral Gate 615, Noise Gate 728, Modulation Delay
760, Direction Mixer 813, Gain 815, Tremolo 832, SubBass 885, Clip Distortion 905, Adaptive
Limiter 938, Multipressor 954, Phase Distortion 986, Exciter 1002, Stereo Spread 1018, Limiter
1020, EVOC 20 Filterbank 1074, Distortion II 1088, Scanner Vibrato 1104, Rotor Cabinet 1121,
Space Designer 1123, Pitch Correction 1173, Channel EQ 1189, Tuner 1208, MultiMeter 1222,
Correlation Meter 1231, BPM Counter 1232, Linear Phase EQ 1234, Match EQ 1266, Delay Designer
1310, Vocal Transformer 1348, Ringshifter 1380, Test Oscillator 1397, Level Meter 1415, Spreader
1444, Sample Delay 1461, Binaural Post-Processing 1590, Pedalboard 1623 (its pedals 1640–2196,
below), Tru-Tape Delay 2050,
Amp Designer 2212, Vintage Tube EQ 2231, Vintage Graphic EQ 2247, Vintage Console EQ 2263,
ChromaVerb 2279, Phat FX 2296, Step FX 2313, DeEsser 2 2331, Bass Amp Designer 2349, Quantec
Room Simulator 2365, Beat Breaker 2419, Single Band EQ 2442, Remix FX 2466, Loudness Meter 2480.
The type's `PLUGIN_NAMES` entry marks the member that keeps the plain table and donor
keys; the others file by variant.

#### Logic's instruments and MIDI effects (Logic 12.4, 2026-10-05/06)

The same two saves per plug-in, each on a fresh blank instrument project with the plug-in
alone on Inst 1 (`instrument-params-<name>-defaults` and `-spots`), gave tables for 33 more
of Logic's own: 20 instruments, eight MIDI effects, ChromaGlow, EVOC 20 TrackOscillator,
Alchemy and Sample Alchemy (text states), and Mastering Assistant from the output strip, and
(2026-10-09) the Limiter, the one output plug-in no group had measured — its pair placed three
rows and left Gain and Output Level, which both moved 0.0 to 0.1 dB, to one-row saves
(`instrument-params-limiter-row*`). The
five Studio instruments (Vintage Mellotron among them) share one engine block typed 312 and
file by variant (`params-312v<variant>.json`), the block being the largest in a slot that
also carries a Channel EQ's and a Gain's. Where the two saves left rows unplaced, coded saves
and one-row saves followed (below); the table at the end counts each plug-in's rows by the
evidence that placed them. What the instruments added to the method:

- **Int32 words in the float block.** Vintage B3 keeps its upper drawbars as integers at
  indices 99–107 (8 reads as the denormal 1.1e-44); a table marks such a word `"kind": "int"`
  and `plugin_params` reads and writes it as the integer.
- **Words past the block.** Vintage B3 keeps most of its state after its 170-word block: the
  lower manual's nine drawbars as int32 words at payload `+1060`–`+1092`, each held again as a
  float at `+1220`–`+1252` (8 at `+1060`, 8.0 at `+1220`, in step in every save; the table
  names the float the int's `mirror` and `--set` writes both), then the pedals, percussion,
  click, EQ, rotor, MIDI channels and the rest as plain floats from `+1260` to `+1768`,
  82 words named in all. A table names such a parameter by payload `offset` (index −1) and
  `plugin_params.decode_payload` reads it beside the block; `project` shows it and `--set`
  writes it. Chord Trigger's Range Low and High, which the two saves could not place, are block
  words 2 and 3 (one-row saves).
- **What Logic does with a written value.** Logic 12.4 opened one `--set` write of each kind
  (`instrument-set-*`, 2026-10-06) — ES1's block floats, ES M's Filter Decay in ms, Vintage B3's
  lower drawbar with its mirror and two floats past the block, ES2's MM2 Amount, the Vintage
  Graphic EQ's bands and Volume — showed each in its Controls view as set and re-saved every
  word as written, but two: a value between slider positions is moved onto one (ES1's Glide
  120 ms came back 124 ms), and a linked word is derived. The Vintage Graphic EQ's band showed
  2.7 dB for a word of 4.0: its display is not linear in the word. Logic's own saves of the
  8.0K band at twelve slider positions (`instrument-params-vintage-graphic-eq-curve*`,
  `-curveb*`: one slider unit is word 0.2) and its default give thirteen (word, shown) points,
  from (−12, −12 dB) through (−6, −3.0), (4, 2.7), (6, 4.0), (8, 8.0) to (12, 12 dB); each band
  carries them as its `curve`, a read interpolates between them and a write inverts, and the
  ends are the band's range. Words written by `--set` are held out of the curve and checked
  against it: Logic moved a written 7.5 onto its slider position 7.6, as it moved ES1's Glide,
  and showed 7.2 dB, the curve's reading of 7.6; the 500 band's −10.0 showed −9.3 dB, the 8.0K
  band's at that word (`instrument-set-vgeq2-*`). A write through the curve itself — 8.0K=5,
  2.0K=1 and 500=−4.5 as words 6.5, 1.538 and −6.909, each between two points — came back on the
  slider positions 6.6, 1.6 and −7.0 and showed 5.2, 1.1 and −4.7 dB; the curve reads 5.2, 1.04
  and −4.65 (`instrument-set-vgeq3-*`). Between its points the curve is good to one display step
  (0.1 dB), not better. The bands carry no `scale`.
- **Each slider's ends** (Logic 12.4, no saves): every Controls row's slider set to its
  AXMinValue and AXMaxValue through accessibility and the display read at each end, the slider
  put back; the displays at the ends are the defaults save's `slider_ends` fact, which
  `test_instrument_range_facts.py` holds every range to (a named end's, Scanner Vibrato's Stereo
  Phase, to `test_stereo_rows.py`), and the save's own word at each ranged row to the table's
  default. A table parameter carries them as `min` and `max` in its own unit, and `--set` refuses
  a number outside (or, where the plug-in's slider is mapped, holds it to the slider's ends with
  a note): 1349 of the 1789 parameters in the 100 tables carry both ends (97 tables hold one or
  more), and 28 more carry one — a slider whose other end reads a word with no number in it
  ("Mute", "Off", "off", "mono", "Fix" or "Click" at the bottom, "inf", "∞" or "Paradise" at the
  top) keeps that bound open, unchecked and with no word to write, the number on its end's
  side unless the default's display sits past it (a slider that runs backwards), and `--set` and
  `chains` refuse a number past the end it has. A row gets none where an end is blank or a number
  of another kind ("32 Bars" at a tempo-synced LFO rate, "1/64t", "+/-127"), where the
  display at the default is not the word the save holds (EVOC 20 PolySynth's Resonance shows
  0.700 for 0.5; Logic truncates a display, so the word may sit one step past it), or where the
  row is a choice; a curve row's range is its curve's (Vintage Graphic EQ's bands, −12..12), and
  a display in s or kHz over a ms or Hz word is the word's own unit. The ends
  were read on the plug-ins measured on the instrument base — the instruments, the MIDI effects,
  the nine effects measured again there — on Mastering Assistant on the output strip, and on the
  2026-09-22 effect groups on copies of Logic 12.4's re-saves of their defaults (the reads are
  `slider_ends` of `stockfx-<group>-defaults-13-0`, Logic 13.0's re-saves, keyed by plug-in name
  first; `dynamics2` was saved after the dynamics spots had moved its first three plug-ins a unit
  off their defaults, so its read covers Adaptive Limiter and Noise Gate alone and the three keep the `dynamics` read; the
  default check holds the display at the default to half its last decimal). A range is the read
  instance's: a mono instance keeps 0 on a stereo-only row (MultiMeter's Gonio Decay, Scanner
  Vibrato's Right Rate), outside it. Delay
  Designer's three dB rows end on "Mute" and carry their tops alone; its two others are toggles;
  Alchemy's and Sample Alchemy's text states carry none; the Controls rows past a multi-FX's
  slider cells (Step FX, Beat Breaker) and some of Alchemy's and Quick Sampler's are not read.
  A row the one-unit move had taken for a toggle (0 to 1) and the slider shows otherwise (Pitch
  Shifter's Cents −50..50, Tape Delay's Stereo Spread −100..100) is a slider again.
- **An indexed row's float sits a step from its slider.** ES E's Wave reads slider 0, float 1
  ("Saw"); its Bend Down "Linked" is −1. A row whose number is shown on one side only
  ("Linked" → "0") matches by that side (evidence `slider`).
- **Not every block follows its rows.** Where the unique value matches run in row order (ES E
  through Vintage Clav, the MIDI effects, ChromaGlow, Sculpture), rows and floats left between
  two value matches pair by order (evidence `order`), and two rows showing one and the same step
  are told apart by their order too. EVOC 20 PolySynth, EVOC 20 TrackOscillator and ES2 do not
  (their value matches run out of row order), so nothing there is placed by order: a row whose
  value step another row shares, or whose display rounds away the step (ES2 shows two decimals
  of floats that move by more), stays unplaced by the two saves until a coded or one-row save
  names its word. Order is the weakest evidence: coded series over every table's order rows
  (`-code2-*` and `-code3-*`, the order rows alone; Mastering Assistant's on the output strip)
  and one-row saves of the three a stereo strip alone shows re-tested 411 and moved 13 — 12 of
  them Sculpture's, mostly a whole envelope group off (Env1's Curve, Vari and Level at 295–300
  belong at 245–250), and Randomizer's Input Range Low (word 3, not 2); the other 398 held. A
  row still placed by order alone, its code carried by several words or none, is read —
  `project` marks it `*` — and `--set` refuses it: 25 rows over 8 tables (Sculpture 12,
  Ultrabeat 6).
- **Coded saves place what value cannot** (evidence `code`; `instrument-params-<name>-code-base`
  to `-codeN`). The rows left are numbered from 1 and row *i* is moved in every save whose bit
  *i* is set — B saves for 2^B − 1 rows — so a word whose pattern of changes across the saves
  equals a code is that row's, whatever its value. A second series over the rows a table still
  listed unmapped and those it had placed by order alone (`-code2-base`, `-code20`…, 2026-10-06:
  ES2's 129 rows in 8 saves, EVOC 20 TrackOscillator's 18 and EVOC 20 PolySynth's 21 in 5)
  confirms, moves or withdraws each; a code carried by one word alone overrules a value match
  of another row at that word, two codes that disagree name nothing there, and a code never
  names a word a one-row save showed to be another row's, a word Logic derives from another
  row's (`linked`), or Logic's own. A coded series can record the wrong row: ES2's second named
  Sine Level at MM3 Amount's linked word, its code moving exactly MM3 Amount's two words, and
  six of its rows moved a word a one-row save names as another row's. Every such row had no
  display of its own move, so a coded row is named only where the Controls view showed its move
  — the default to check the word against (looked up by the row's full name, `Effects Reverb`,
  not its label). One-row saves of the rows so withdrawn
  (`-single*`) put ten of them at another word (ES2's Sine Level at 36, not 52; its Osc2
  Digiwave at 17, not 133; Sculpture's Random Group at 326, not 448) and three at the word the
  code had named. Two rows have no control the view can move and stay unnamed: the first of
  the Vintage B3's two Reverb rows under General (the second is `General Reverb (2)`, named by
  its code), and EVOC 20 TrackOscillator's Stereo Mode, which shows
  the insert's format (a pick of Stereo/Stereo does not take). Coded saves placed ES2 +32, EVOC
  20 TrackOscillator +20 (the twelve Quantize note toggles among them), EVOC 20 PolySynth +8,
  Modulator +4 and 67 of the Vintage B3's words past the block, and confirmed or moved the
  order placements above. The staged codes are keyed by row name and the builder refuses a
  naming under which they map to rows out of order: renaming a repeated row once shifted every
  later code by one.
- **One row per save settles the rest** (evidence `row`; `-row00` the base, `-row01`… one row
  moved each): the words that differ from the save before are the row's. A row that moves one
  word is named at it; one that moves several is named at the first with the others listed
  under `linked` (a macro, or a word Logic derives; Ultrabeat's Osc2 LvlViaAmnt and five more each
  move a second word some 250 words on, `instrument-params-ultrabeat-single*`). `--set` writes such
  a row's own word where the linked word is the next one (ES2's nine MM Amount rows): Logic's load derives it
  (`instrument-set-es2-resave-logic-13-0-1`: MM2 Amount written alone, word 47 came back as its value);
  a row of another shape (ES2's VecEnv Select Point moves four words, VecEnv Time one far off)
  is refused as unmeasured. Such a save also corrects the two-save
  pass: Sculpture's Env1 and Env2 rows show the same labels, defaults and steps, and the pass
  had named Env2's words Env1's by order — a one-row save that moves a word by exactly the
  row's displayed step takes it back (ES2's vector envelope and Sculpture's envelopes), and the
  row so displaced is measured again in a second series (`-again00`…). A third (`-single00`…)
  takes a popup to its next item, and a row Logic shows inactive (ES2's MM7 Via Invert, Osc2
  Digiwave) after a save that sets the row it waits on (MM7 Via; Osc2 Waveform to Digiwave). A 0/1 row cannot take a
  word that way, since any toggle fits. A save that moved one row and changed one word alone
  has named that word whatever the pair said: a value or order placement of another row there
  is withdrawn (ES2's Filter 2 Cutoff at 2, which Macro Tuning alone moves; Sculpture's Env1
  Record Enable at 272, Env2 Target 1 Enable's), and a word two rows each move alone is
  Logic's own and stays unnamed (Sculpture's 335, moved by MorphControl Pad and MorphControl
  Env alike; Env1 Sustain Point left it).
- **Text states** (Alchemy, Sample Alchemy): after the marker `46ia` the state is Alchemy's
  own `Key = value…` lines in `<section>` blocks (`source[1..4]` repeat every key, so a key is
  `section[n].key`). A table with `"state": "text"` names a row by `key` and a `scale` (its
  first field, ×1 or ×100); `project` reads it, `--set` refuses it (writing would resize the
  record). Few rows show their key's figure as a plain number — five of Alchemy's 403 moved
  rows, two of Sample Alchemy's — and coded saves (nine for Alchemy's 398 rows left, six for
  Sample Alchemy's 41) named none more. In Alchemy a row's move changes many keys at once: 60
  rows' codes were answered by several keys and the 41 single answers were other parameters'
  keys (Pan C landed on an effect slot's On word). In Sample Alchemy 35 rows' moves changed no
  key on their code at all and the three single answers were again other parameters' (Glide on
  a filter's resonance). The Controls rows are the performance view over per-source keys, not
  the keys themselves. The tables keep the value matches; the saves are staged.
- **Chunked states** (Sampler, Quick Sampler, Drum Kit Designer; External Instrument, Auto
  Sampler, I/O): `MELCPMAS` and `MELCTSPP` re-serialise on save — the Sampler's words shift
  by four bytes between its two saves — so no offset names a parameter. The pairs are staged
  (`instrument-params-sampler-*` and the rest) for a decode of the chunk structure later.
- **Scripter** exposes no parameter with its default script, **Auto Sampler** none at all, and
  I/O's two words are not told apart; none of the three has a table.

**Under Logic 12.4 the tables read what Logic shows.** Every plug-in of the amp, delay and
reverb, multi-FX and utility groups was opened again on Logic 12.4's re-saves and its Controls view read without a save
(2026-10-06): 26 plug-ins, 314 parameters agree with `decode_payload`
to the display's precision and two differ only in how 0 and 0.25 are shown (Vocal Transformer's
Grain Size "Auto", Tru-Tape Delay's Time "1/4"). So the values 12.4 restated on re-save — the
Pedalboard macros, Tuner's Reference, ChromaVerb's Freeze and Damping ratio — are what its
sliders hold, not a display grid.

| plug-in | type | floats | Controls rows | named | value / slider / order / code / row |
|---|---|---|---|---|---|
| ES E | 203 | 17 | 16 | 14 | 13 / 1 / 0 / 0 / 0 |
| ES M | 201 | 16 | 15 | 14 | 10 / 0 / 0 / 4 / 0 |
| ES P | 202 | 27 | 26 | 22 | 15 / 0 / 0 / 7 / 0 |
| ES1 | 189 | 40 | 37 | 27 | 26 / 1 / 0 / 0 / 0 |
| EFM1 | 219 | 70 | 37 | 29 | 20 / 0 / 0 / 9 / 0 |
| EVOC 20 PolySynth | 220 | 144 | 45 | 31 | 21 / 0 / 0 / 8 / 2 |
| Klopfgeist | 158 | 15 | 7 | 6 | 4 / 0 / 1 / 1 / 0 |
| Vintage Clav | 223 | 66 | 57 | 41 | 14 / 0 / 1 / 26 / 0 |
| Vintage Electric Piano | 213 | 42 | 38 | 33 | 19 / 0 / 2 / 12 / 0 |
| Vintage B3 | 216 | 170 | 137 | 88 (15 int32) | 3 / 0 / 0 / 70 / 15 |
| Retro Synth | 279 | 904 | 66 | 38 | 16 / 0 / 0 / 22 / 0 |
| ES2 | 214 | 190 | 189 | 76 | 9 / 0 / 0 / 32 / 35 |
| Drum Synth | 281 | 1400 | 11 | 7 | 0 / 0 / 0 / 7 / 0 |
| Transposer | 290 | 20 | 17 | 14 | 0 / 0 / 1 / 13 / 0 |
| Note Repeater | 303 | 10 | 8 | 8 | 4 / 0 / 0 / 4 / 0 |
| Randomizer | 304 | 10 | 8 | 6 | 1 / 0 / 0 / 5 / 0 |
| Modifier | 305 | 8 | 5 | 3 | 3 / 0 / 0 / 0 / 0 |
| Velocity Processor | 307 | 19 | 9 | 7 | 4 / 0 / 0 / 3 / 0 |
| Chord Trigger | 308 | 10 | 9 | 6 | 2 / 0 / 0 / 2 / 2 |
| Modulator | 309 | 29 | 25 | 19 | 2 / 0 / 0 / 16 / 1 |
| Arpeggiator | 300 | 65 | 48 | 15 | 8 / 0 / 1 / 6 / 0 |
| Scripter | — | — | 1 | 0 | no table |
| ChromaGlow | 321 | 26 | 18 | 10 | 4 / 0 / 0 / 6 / 0 |
| EVOC 20 TrackOscillator | 188 | 144 | 48 | 34 | 13 / 0 / 0 / 20 / 1 |
| Sculpture | 222 | 580 | 319 | 210 | 49 / 1 / 12 / 124 / 24 |
| Ultrabeat | 238 | 9875 | 338 | 159 | 10 / 0 / 6 / 143 / 0 |
| Studio Bass | 312, variant 2998 | 5020 | 19 | 12 | 4 / 0 / 1 / 7 / 0 |
| Studio Horns | 312, variant 2991 | 5020 | 17 | 11 | 5 / 0 / 0 / 6 / 0 |
| Studio Piano | 312, variant 2997 | 5020 | 6 | 5 | 2 / 0 / 0 / 3 / 0 |
| Studio Strings | 312, variant 2994 | 5020 | 16 | 11 | 5 / 0 / 0 / 6 / 0 |
| Vintage Mellotron | 312, variant 2990 | 5020 | 12 | 8 | 4 / 0 / 0 / 4 / 0 |
| Vintage Graphic EQ | 285 | 17 | 16 | 13 | 3 / 0 / 0 / 10 / 0 |
| External Instrument | — | — | 9 | 0 | no table |
| Mastering Assistant | 320 | 105 | 18 | 13 | 5 / 0 / 0 / 8 / 0 |
| Limiter | 199 | 13 | 7 | 5 | 3 / 0 / 0 / 0 / 2 |

**Mastering Assistant** (measured 2026-10-06, the pair
`instrument-params-mastering-assistant-*`; `instrument-fx-mastering-assistant-logic-13-0-1` is Logic 13.0.1's save of one put there) is not in any Audio FX menu: the output
strip's own Mastering slot puts it on the output channel as an ordinary effect slot, `GAME`
320 with a 105-float `GAMETSPP` block, after a sheet explaining that it wants a finished mix
to analyse (OK). Its Controls view shows 18 rows; 13 are named (Bypass, Loudness
Compensation, Custom EQ, the three EQ bands' frequency and gain, Width, Auto EQ, Excite,
Loudness), the five left popups and buttons (Mode, Character, Reanalyze, Start/Pause, Reset).

Not measured this way: Sampler, Quick Sampler, Drum Kit Designer, External Instrument, Auto
Sampler and I/O (chunked states, no float block; their pairs are staged) and Drum Machine
Designer (no plug-in record at all).

### Donor rules

A plug-in's mono and stereo records are the same length on every plug-in measured (eighteen,
`stockfx-*-defaults` against `-mono`, 2026-09-22): the width is in the fields above, and
re-stamping them is how a donor of one width goes onto a channel of the other (Logic has
accepted that for the Compressor, `chains`). The records that read longer were edited ones — a
save made after a plug-in's window was opened carries the record with a compare block
appended — which is why `bin/regen_data.py` harvests each group's never-opened strip only.
Should a plug-in's records ever differ in length by width, `harvest_donors` files a real
record per width (`<type>-stereo-v5`, `fixed_width` in the manifest) and `add-plugin` takes
the channel's.

An instrument is filed by its slot header, not by the first float block in its state:
`<type>-v5` for a `GAME` one (Sample Alchemy beside Alchemy as `313v2465-v5`), `<code><word>-v5`
for a `MELC` one (`ANML-v5` Drum Kit Designer, `InWr4-v5` Studio Piano, whose state holds the
block typed 312 that all five Studio instruments share). It is not re-stamped to a channel's
width: the channel takes the instrument's (`instrument-*-logic`). A slot with a header and no
state is not harvested.

Space Designer's record names its impulse response by path — twice, once beside a file
bookmark that carries the volume name — so the public saves and the donor cut from them have
that path replaced in place at the same length (`tools/stage_public.py`, counted under
`scrubbed` in the manifest); a strip given the donor loads with no IR until one is chosen.

A slot record can only be cloned into a project when:

1. **The class version matches.** Logic upgrades records on save — a project opened in a newer
   Logic rewrites `UCuA` v4 as v5 — so re-read the target before sourcing a donor.
2. **The width is set to the target channel's**, per above.
3. **The plugin type already exists somewhere reachable.** In-project donors are safest; plugins
   that appear in no session (Enveloper, Gain, ChromaVerb) are declared in the chain config and
   pulled from a saved `.cst`.

### Labels and provenance

Slot preset labels (`"<name>.pst"`) and a strip's self-identifying name/category (at `UCuA+52`,
two 64-byte fields) are null-padded fixed-width — rewritable in place with no length change. A
clone inherits the donor's, so both are re-stamped or the file misdescribes itself.

### Latency

Logic's Low Latency Monitoring mode works *by bypassing* plugins, so **a bypassed plugin sheds
its latency**. Hovering a plugin slot shows its exact latency in samples and ms. Watch for
lookahead: the Enveloper's is a real delay, and a dialled transient setting can carry tens of
milliseconds of it.

## `graft` — build a chain shape no saved strip has

A `.cst` is two independent layers: the **OCuA header** (routing — output bus, sends, fader,
channel identity) and the **slot region** (the plugin chain). Neither can be synthesised, but both
can be *transplanted*. Grafting takes a target channel's header and a donor's slots:

```
target_header[:seam] + donor[seam:]        seam = w7 + 0x24
```

Header words (uint32 LE): `w7` @0x1c = header length; `w10` @0x28 = channel number (high bytes)
plus a type flag in the low byte — **0x40 track · 0x42 bus · 0x43 instrument · 0x4C output**
(verified against every strip in the library; the folder is ground truth).

Confirmed in Logic — a grafted vox strip (vox header + overhead EQ→Comp slots) loaded and
re-serialised correctly.

**What a graft does and does not carry.** The header half gives the target's channel identity and
type. It does **not** give the target's *sends*: those are child records that live **after** the
seam, so a graft inherits the **donor's** sends. (`Vox - Lead.cst` carries three 44-byte send
records — Slapback/Plate/Hall — and a graft off an overhead donor has none of them.) Where sends
matter, either re-add them after loading, or skip the strip entirely and apply `.pst` plugin
settings to the existing channel (see below), which disturbs no routing at all.

Use it from a spec — a preset takes either a `template` or a `graft` pair:

```jsonc
"Vox Tracking": {
  "graft": { "routing_from": "…/Vocals/Vox - Lead.cst",   // keeps vox routing
             "chain_from":   "…/Drums/OH L.cst" },        // gives EQ -> Compressor
  "label": "Vox Tracking",                                 // else the donor's labels persist
  "eq":   { "hpf": {"freq": 90} },
  "comp": { "circuit": "VintageOpto", "threshold": -21, "ratio": 2, "attack": 18, "release": 120 }
}
```

`label` matters: slot preset labels (`"<name>.pst"`) live in fixed **67-byte null-padded fields**,
so they are rewritable in place — without it a grafted strip keeps the donor's names and shows up in
Logic as e.g. "Clean Up Snare" on a vocal.

`build` also re-stamps each strip's **provenance** record — the 64-byte name + 64-byte category at
`UCuA+52` that says which `.cst` this is. A clone or graft inherits the donor's, so without this the
built file claims to be its donor (and `diff --library` compares against the wrong strip).

## ⚠️ References are labels, not loaders

A channel's `.cst` reference sets what Logic shows on the **Setting** button. It does **not**
load the chain: Logic renders the plugin-slot records stored in the project, and a channel with
a reference but no slot records shows an empty Audio FX column. Verified against Logic's own
save-time `WindowImage.jpg`. Changing a chain means replacing the slot records (see the Surgery
Test note), not repointing the reference.

## The track list, stacks and channel levels

Three record types describe a project's tracks, and none is self-describing.

### `karT` — the track list

Runs are separated by zero-size marker records; the run holding `NumberOfTracks + 1` entries is
the **arrange list**, and a record's `key` is its display position. 58 bytes at Logic 12,
**57 at Logic 11**.

| offset | meaning |
|---|---|
| `+0` | u32 flags; `0x1` base, bit `0x04000000` = hidden, bit `0x20000000` = **track off** (the power button; switching one on in Logic cleared it and nothing else), bit `0x10000` on the selected row when it is an instrument |
| `+4` | u32, 0 on a fresh row; a word on rows inside some stacks — not the group, which never changes it |
| `+8` | object id in the Environment's space |
| `+14` | **1 = this row sits inside the stack above it**, 0 = header or top level. Holds on every row measured, including the Click and trigger-aux rows inside Drums MIDI that carry no stack index on their channel; a dragged-in track goes 0 -> 1 |
| `+24..39` | the row's own UUID |
| `+40` | bit `0x80` = expanded (stack headers, and every fresh top-level row; no member row); bit `0x20` = selected |
| `+43` | `0x40` on the selected row |

The second long run (76 rows here) is a flat list of every track object in mixer order — it
is not the arrange hierarchy.

### `ivnE` — the Environment objects

| offset | meaning |
|---|---|
| `+0` | channel-object type in the low 16 bits, the build's: **1800** at class 12 from Logic 12, **1760** at class 12 from Logic 11.2, **1728** at class 11; mixed projects set flag bits `0x4040` in the high half on some tracks (ten of 69 in one mix), so mask before comparing |
| `+16` | object id — what `karT+8` points at |
| `+24` | u32 **group bitmask** (bit N−1 = group N; 0 = none; a channel in groups 1 and 4 reads 9) — see Groups below |
| `+38` | u32 **parent**: the object id of the stack this track was dragged into (0 if never dragged). Ids reach 500, so all four bytes matter |
| `+45` | state: 0 on a fresh object, 1 after its first save, 3 after the next |
| `+80` | 1 on the selected object only |
| `+82` | u32 per-object stamp: a fresh object gets its pattern's plus the pattern's `+86` (64 or 66); a channel insert moves every object above the pattern's up by 66 |
| `+86` | u16, `0x42` on a fresh object (`0x40` on older ones) |
| `+154` | kind; **0** marks a grouping object — folder stacks, plus Logic's own Preview/Click/Master |
| `+158` | u16-length-prefixed name, immediately following, padded to an even length; UTF-8, the length in bytes (`names-non-ascii-logic`); written the same way, 1 to 127 bytes: Logic 12.4 kept names of 64, 96 and 127 bytes as written (`names-long-*`, 2026-10-02), and no longer one was tried |
| name end | u16 = the bound channel's owner + 1, kept live when owners shift; +3 on a stack object holds its Sub number |
| last 16 bytes | the object's instance **UUID** (v1, `94 c0 11 ef` in the middle) |

### Which channel an object is, and where it routes — `OCuA` tail

The channel record's payload length varies per session (257, 265, 269 bytes at one class
version), so these are addressed from the end. At class 7 (Logic 12):

| offset | meaning |
|---|---|
| `[len-48 : len-32]` | the bound Environment object's instance UUID — the link from a channel to its object |
| `[len-32 : len-16]` | the **output destination**: the UUID of the channel it feeds (drums -> `Bus 1`, guitars -> `Bus 5`, returns -> `Output 1-2`); all-zero on Sub/Master/Output strips |
| `[len-16 : len]` | the **input**: the UUID of the `Input N` channel record an audio track records from (Audio 1 and a fresh track on Input 1 both point at `Input 1`); zero on everything else |
| `+110` | the **Sub number of the stack** the channel sits in (drums 1, bass 2 … Drums MIDI 7), 0 otherwise |
| `+24, +25` | `01 01` once bound |
| `+60` | NUL-padded label with a leading space: ` Audio 1`, ` Sub 1`, ` Bus 15` |

Holds on every in-use channel of the sessions measured and the template. **Folder stacks bind to
the `Sub 1-7` strips**, which is where a stack's fader lives; the three kind-0 objects bound to
Aux strips (Room, Drum FX, Vox Verb) are input-less auxes, not stacks. `services/mixer/binding.py`.

A class-6 record as Logic 11.2 writes it is the class-7 record without its last 32 bytes: the
bound object's UUID is the last 16, and it carries no destination or input UUID. Every in-use
channel on two Logic 11.2 saves binds there, at payloads of 205 to 233 bytes; Logic 12's
re-save of the same song grew every channel record by 32. Writing a route there is refused:
`routing` and the track adds refuse such records, and the commands refuse the format before them.

A class-6 channel routes by index words, which a class-7 record keeps beside its UUIDs:

| offset | meaning |
|---|---|
| `+92` | u16 **output**: `0xFFFF` none; below half the device's input count the pair `Output 2w+1-2w+2`; from there `Bus w − half + 1` |
| `+94` | u16 **input**: `0xFFFF` none; on an audio channel `Input w+1`, or the pair starting there when `+86` is 1; on an aux `Bus w − base + 1`, where the base is half the device's input count when `+86` is 1 and the whole count when 0; a value past the 256 buses is another kind of source and is not read |
| `+86` | input format: 0 mono, 1 stereo |

The device's input count is the count record's `+36`. On the Logic 12 saves on hand the words
name what the UUIDs name — every output, every audio input, every aux fed by a bus — but for
backups that each caught one aux a save after its input turned stereo: `+86` read 1 and the
word still counted from the mono base (Bus 26 for Bus 10), and the next save rewrote it. A
writer here sets the words with the UUIDs (`route_words`, `stack_place`). Every audio track fed
by an input pair on those saves has `+86` at 1, and none with `+86` at 1 takes one input, so
`set_input` refuses either mix; the width writer sets `+86` and binds the pair or the single input with it (`routing.fit_input`). On two Logic 11.2
saves they name what Logic 12.4 bound by UUID when it converted each, every in-use channel
(`logic-11-2-a-converted`, `-b-converted`, 2026-10-02). `binding.output_labels` and
`input_labels` read either; a channel neither can read is left out, never called unrouted.

| file header word (u16 at +4) | `ivnE` class | channel-object type | `OCuA` class | written by |
|---|---|---|---|---|
| 2513, 2512 | 12 | 1800 | 7 | Logic 12 |
| 2514 | 12 | 1312 | 7 | Logic 13.0 |
| 2511 | 12 | 1760 | 6 | Logic 11.2 |
| 2510, 2509 | 11 | 1728 (1736 and 1752 occur, unread) | 6 | before 11.2; no channel binds by UUID |

**Logic 13.0 writes 2514** (eleven twins `*-13-0-logic`: Logic 13.0 (7801)'s re-saves, with no change, of
12.3.1 saves of the blank, a summing and a folder stack, the native inserts, two sends, a volume fade, an
instrument track, a MIDI split, a group, a tempo point and markers, 2026-11-06; `test_logic_13_0_twins.py`
lists every byte 13.0 moves and fails on any other). Logic 13.0.1 (7801.111.1) writes 2514 as well
(`monochain-rotor-turn-ours-resave-13-0-1-logic`, 2026-12-14). What 13.0 changes:

- the song record (`gnoS`): 2514 at `+4` and `+1906` (12.3.1 wrote 2513 at both, and at `+704` and `+2497`,
  which 13.0 leaves at 2513); a byte at `+2457` 0 → 8;
  single bytes and one fresh UUID among its display words, so it grows by 40 bytes or not at all;
- every environment object (`ivnE`, and the `snrT` record): the type words at `+0` and `+114` 488 lower
  at the same record class — 1800 → 1312 for a channel object, 1000 → 512 for the MIDI click object,
  1128 → 640 for `snrT` — so the readers take either word (`CHANNEL_OBJECT_TYPES`, `metronome.CLICK_TYPES`);
- each of the 32 `lytS` records: a u32 at `+12`, 0 before, the same list in every twin (4..124 by 4 in a
  fixed order, one 0xffff);
- the audio file record: the u32s at `+0` and `+4` 920 → 952 (`+0`'s high bits, 0 in every public file, kept);
- one `gnnT` record (594 bytes: 586 zero, then u32 18 and u32 100) and one `ktSU` (8 bytes) — the undo
  stack, which 13.0 saves into the project. A no-change re-save writes `ktSU` as zeros and no step; a save
  after one edit writes `1, 1` and one `lESU` record per step: u32 the name's length, u32 0, the name as the
  Undo menu shows it ("Split Regions", "Change Channel Strip Setting"), then two copies of the records the
  step touched (`regions-c04-crossfade-split-logic`, `strip-reference-reset-logic`). Nothing here reads them;
  a writer carries them through unchanged;
- `MroC`, the MIDI inputs at save time (a count at `+2`, 100 bytes each, the name at the entry's `+4`): 13.0
  lists five — Logic Pro Virtual In and Touch Keyboard A–D — where 12.3.1 listed one or two;
- the selected-row marker (`selection.py`: `karT` row `+43` 0x40) is cleared on every selected row but one;
  the object's `ivnE +80` and the song record's `+94` stand. What a 13.0 add sets there is unmeasured;
- channel record `+80` 8 on channels carrying keyed records (4 there is the loaded setting: "Strip
  references, per channel"); `+128` 1 on two instrument channels; the Smart Controls archives' trailing 16-byte stamps;
  a byte each in three `qSxT`, one `gRuA` (the piece-number byte past the name) and three `vEuA` records, unread here.

Three of the eleven bases — the earliest saves of the blank — also gained what the other eight 12.3.1 saves
already carried: `+42` 3 on every channel record, `+67` 3 on `nCuA`, the Klopfgeist channel's Smart Controls
archives at keys 7 and 8 with their flag words (the record 20 bytes longer), one more `karT` row, the song
record at its full size (about 21 kB, not 11 kB), two words after each channel object's name (2, 250)
zeroed, the click object's rows filled. That is the state of a project once saved again, not 13.0's.

Every reader — channels, objects, rows, stacks, slot chains, sends, routing, automation lanes, regions,
groups, tempo, markers, sections, references, metronome — gives its 12.3.1 answer on the twins
(`test_logic_13_0_readers.py`); a writer takes 2514 once its capability row names it. 13.0 re-saves this tool's 2513 writes as
12.4 did: the chains
copy came back with 12.4's key layout and channel records byte for byte but for `+80`, and the split with
its entries as written (`strip-reference-chains-resave-13-0-logic`,
`regions-c05-crossfade-split-ours-resave-13-0-logic`).

Five more 13.0 saves, made on copies of 13.0 saves (2026-11-12, `test_logic_13_0_saves.py`):

- **The undo stack is loaded, kept and grown.** A no-change Save As of the reset save writes its step and
  `ktSU` `1, 1` back unchanged (`undo-a01-resave-13-0-logic`); every edit appends a `lESU` step named as the
  Undo menu names it — Create Track, Insert, Split Regions — and `ktSU` holds the count twice
  (`undo-a02-create-track-13-0-logic`, `regions-d01..d03`). A writer here adds no step and carries the stack as
  the input holds it, `ktSU` and every `lESU` byte for byte — what Logic's own re-save does, and did with the
  step this tool's split carried (`regions-d04-split-ours-resave-13-0-logic`).
- **A 13.0 add marks the new row as 12.x did**: `karT` `+40` 0x20 and `+43` 0x40, the object's `+80`, the song
  record's object id and 1-based row (`selection.py`), and it leaves the previous row's `+43` mark where an
  edit set it (`regions-d03-add-track-13-0-logic`: the import had marked Audio 1's row), which `select_rows` clears.
- **A found file reads present under 13.0**: an import of a tone onto the 13.0 twin of the blank writes the
  present byte 1 and `+4` 952 (`regions-d01-import-13-0-logic`), so the skipped-file byte's meaning holds.
- **This tool's split equals Logic 13.0's on a 13.0-born project**: `regions --split 1=3` on that import, the
  format gate opened for the run, gives the regions, region records and file record of Logic's own split at
  bar 3 (`regions-d02-split-13-0-logic`) but for the region records' time word (payload `+42..+50`) and UUID (16
  bytes, 47 before the record's end: it moves with the name's length) and the file record's path buffer. Logic 13.0's no-change re-save of that split
  (`regions-d04-split-ours-resave-13-0-logic`) keeps every record as written but the song, sequence and
  undo-step records it rewrites on every save, the file record's path buffer, the second piece's piece-number byte (48 past its name,
  `+136` here; 0 → 1, 13.0's home of what 12.x kept at `+130`; `regions-a10`'s piece too) and the
  selected row's `+43` mark (0x4c → 0x0c: cleared, as on every 12.3.1 row 13.0 re-saved). So on a 13.0-born
  project the split writer's output is what Logic writes; the `+2` and piece-number differences between
  `regions-c05` and `regions-c04` were the 12.3.1-born base's.

Regions under 13.0 (2026-11-12, `regions-d05`..`d20`, `test_logic_13_0_regions.py`):

- **Logic 13.0's own edits, one save each on the split save** (`regions-d05`..`d12`: Edit > Move > To Playhead,
  Length > Halve, Trim > Region Start to Previous Region, the inspector's Loop and Mute, a rename, Fade-In Time
  and Fade-Out Time 500). They write bookkeeping this tool's edits never do: a touched record's piece-number byte (48 past its padded name) takes
  its piece number; a length change keeps the cut-off tail as a third region record no entry points at (owner 2,
  counted in the file record's region count); the start trim writes a signed tick word 15 before the record's end
  (−3840, the bar it moved, one sample) and the u32 11 before the end is rewritten by the halve and the trim
  (values pinned, meaning not claimed); the rename clears the "current" bytes (region `+38`, file magic+7) on the
  other records; the move raises two tick words of the track's object (`+279`, `+327`) by the distance moved.
- **This tool's writes on 2514 inputs** (the gate opened for the run): the same eight edits (`regions-d13`), the
  MIDI move, trim, split, loops and rename on the 13.0 twin of the MIDI split (`d15`), the parameters, crossfade
  and colours (`d17`) and an import onto the 13.0 twin of the blank (`d19`) list and read as Logic's own saves of
  the same edits (`facts` and the container entries equal) and differ from them in that bookkeeping alone.
- **Logic 13.0's re-save of each** (`d14`, `d16`, `d18`, `d20`) keeps every record as written but the touched
  piece's piece-number byte and the row's `+43` mark — the MIDI write byte for byte. It does not add the tail record, the
  tick words or the "current" bytes its own edits write. The import's re-save rewrites the imported WAV inside
  the package to Logic's own form and the file record for it (the 13.0 leading word 952 where the 12.3.1 template
  wrote 920, the size, the word at magic+530) and sets the row's content flags (`+2` 0x14, `+43` 0x0c) that every
  audio track's row with a region carries on every Logic save on hand. `--audio` writes the format's leading word
  and the row flags itself (`audio_write.with_leading_word`, `tracklist.with_content`): against Logic's own
  import the file record then differs in the size and chunk words of Logic's copy of the WAV alone, and the row in
  the selection bits alone (`test_logic_13_0_regions.py`, `FreshImportTest`).

The one-write commands under 13.0 (2026-11-12, `<family>-ours-13-0` and `<family>-ours-resave-13-0-logic`,
`test_logic_13_0_writers.py`): twenty-six writes on the public 13.0 twins, the gate opened for the run, each re-saved by
Logic 13.0 with no change; every pair reads the same through its command's reader. The song record (`gnoS`) is left out of every record comparison and compared on its own (`test_logic_13_0_song_record.py`,
the 101 `<family>-ours-13-0` pairs). Six re-saves change its length (`arrangement` +320, `songs` +480, `markers` and
`arrangement --fill` +40, `split-sections` and `strip-silence` −40). In the other ninety-five every difference is one of
three things:

- **a registry entry's value** — the UUID of a 24-byte entry or the time fields of a 16-byte one, the entry's type and id
  unchanged — on types 0x0e, 0x14, 0x20 and 0x21: 13.0 mints those again on a save, some entries of a run and not others;
- **the byte at `+922`**, display state: 0, 2, 4 or 6 on these pairs, whatever the write;
- **a word the family's staged write left and 13.0 set** (each staged write but `add-track-opening` holds its input's; the writers set `+910`/`+914` and
  `+890`/`+891`, as their rows say):

  | word | after | the write | 13.0's re-save |
  |---|---|---|---|
  | `+910`, `+914` u32 | a row added, moved or selected (`add-track`, `apply-template`, `migrate`, `reorder`, `stack-create`, `stacks --move-out`) | the input's | the selection words `+210`, `+214` as the write set them. These two hold the selection the session opened with: Logic's own edit moves `+210`/`+214` and leaves them (New Audio Track on `undo-a01-resave-13-0-logic` selected row 2 and left 1 here, `undo-a02-create-track-13-0-logic`; `regions-d01-import-13-0-logic` and `width-toggle-stereo-13-0-logic` the same), and a save after a fresh open holds the selection in both places (every re-save of these pairs; Logic 12's the same, `nest-inner-ours-resave-logic`). A project never opened from a file holds 0 at `+914` (`blank-base`, `tracks-two-audio-logic`). `registry.set_selection` writes the row here with `+210`/`+214`, so a write holds what Logic's re-save of it holds: `add-track` and `stack-create` made on these inputs differ from the staged re-saves in the minted values and `+922` alone (`test_logic_13_0_song_record.py`, `FreshRowWriteTest`). Logic 13.0's re-save of an `add-track` that wrote them keeps all of `+94`, `+210`/`+214` and `+910`/`+914` (2026-11-25: `add-track-opening-ours-resave-13-0-logic` on a 13.0 save, `add-track-opening-12-ours-resave-13-0-logic` on a 12.3.1 save; `WrittenSelectionTest`) |
  | `+890`, `+891` u8 | `signature --time 3/4`, `6/8` | 4, 2 | 3, 2 and 6, 3: the meter Logic shows, its numerator and the denominator's log2 (3 and 2 on `signature-meter-3-4-logic`, Logic's own 3/4; 3 and 3 on its 3/8, `signature-meter-3-8-logic`; 4 and 2 on `blank-base`). `signature --time` at bar 1 writes both on a song with the one meter (`signature_write.set_time_signature`); a song that changes meter later can hold the later meter there |
  | `+802` u32 | `tempo --set` | 159156900 | 159192982: a time word that follows the tempo |
  | `+110` u32 | `tempo --add`, `--ramp` | 1400000 | 1000000: the LCD tempo |
  | `+1722` u8 | `send --remove` | 3 | 0; not decoded — 2, 3 and 4 on Logic's own saves of a first, second and third send (`send-bus-1-logic`, `send-two-base-3-logic`, `send-three-base-4-logic`), 0 on `blank-base` |
  | `+1723` u8 | `hide` | 0 | 8 (16 on `solo-audio-2-logic`, 0 on `blank-base`): flags, not decoded |
  | `+222` u8 | `stacks --convert`, `quantize-drums` | 0, 6 | 4: display state, as `+922` |
  | `+928`, `+932` u32 | `automation`, `midi`, `markers` edits | the input's (28 and 4; 44 and 52; 4) | 0: state the input save carried |
  | `+990` u16, `+999` u8 | `drums-to-midi`, `quantize-drums` | 65535, 229 | 0, 228: as above |

- **As written** but for the Klopfgeist channel's `+80` (0 → 8, on every 13.0 re-save of a twin that lacks it) and a
  moved row's cleared `+43` mark — or in nothing at all: rename, levels, route, bypass, colour, hide, reorder, group,
  markers, tempo, metronome, `stacks --move`, `midi --transpose`.
- **Logic completes words the writer leaves**, the content as written: a new environment object made from a 12.x
  template kept its 12.x type word (1800 at `+0`/`+114`), which 13.0 rewrote to 1312 — `send --add`'s aux and
  `stack-create`'s header object; `arrangement --add`'s `snrT` likewise 1128 → 640. The writers give a new object the
  project's format's word (`environment.typed_for_format`, `OBJECT_TYPE_BY_FORMAT`,
  `ARRANGEMENT_TRACK_TYPE`), so a fresh arrangement write is 13.0's re-save of it byte for byte but the Klopfgeist
  channel's `+80`. `signature --time` leaves two
  meter-derived tick words in the track's object (`+222`, `+278`: 3840 → 2880 for 3/4) that 13.0 recomputes, and 13.0
  writes the signature record's two events in the other order (the key before the meter).
  `automation --set` on Pan leaves the channel's static pan (`OCuA +89`) and the lane record's value word, which 13.0
  sets from the lane. `add-plugin` on a bare channel leaves `OCuA +81` (0 → 2). A row the write adds or re-lays gets
  its UUID regenerated on the mixer-order run's last row (`add-track`, `send`, `stack-create`), the stack header row
  `+2` 0x01 and its mixer row `+2` 0x14 (`stack-create`) — the selected flag every selected instrument, aux and Sub
  row carries in Logic's saves and never an audio track's, and the 0x14 every mixer-order row of a track carries, both
  written (`selection.select_track` by the channel's kind, `tracklist.clone_flat_row`), the instrument track's row `+2` 0x14 / `+43` 0x0c once a
  MIDI region sits on it (`beats place`) — the content flags the import writes and `midi_write.add_region`
  writes too (`beats place`, `midi --region`, `drums-to-midi`), so a fresh `beats place` differs from 13.0's re-save of
  it in the per-save churn alone (`test_logic_13_0_writers.py`).
- **Logic moves the key range** on the slot families, as 12.3.1 does: after `remove-plugin` and `clear-slots`, 13.0 lowers the
  shown-slot word every channel repeats at `OCuA +30` (and its copy at `nCuA +61`) to the shorter chain; after all four
  it moves the trailing keyed archives of every channel carrying them (three on these saves) down with the reference,
  byte for byte — one key after a remove, replace or swap, seven after a clear (14/15 → 7/8), which regenerates the
  cleared channel's pair (5357/1392 B → 303/907 B) — and shortens each of those channels' records by 4 B a key moved,
  to 237 B after the clear (`test_logic_13_0_range_moves.py`). The chain reads the same. The staged remove and clear
  held the range as the input had it, the replace and swap a key higher; on this save the writers lay it out themselves
  (a removal as "The range comes down with the longest chain", above, states), so a fresh remove, replace or swap on
  the same save is 13.0's re-save of the staged write record for record, and a fresh clear differs in the cleared
  channel's two archives alone (`test_logic_13_0_writers.py`). Logic 13.0 re-saved a write of each laid out this way,
  and of `tracking-chains`, whose Pro-C 2 → Compressor is a replacement, with every record as written — the cleared
  channel's archives regenerated, a byte of the new Compressor's slot set — so the rows take 2514
  (2026-11-23, `<family>-fresh-ours-resave-13-0-logic`, `test_logic_13_0_fresh.py`). A save made as the first project
  after Logic's launch is not held against a writer: one came back with an untouched instrument channel's object
  named Untitled and its slot labelled `Untitled.aupreset`, which the second re-save of the same write does not show
  (`remove-plugin-fresh-ours-resave-after-launch-13-0-logic`).
- **A channel's input follows its width.** The staged `width --stereo` left the single input on a stereo track, and
  13.0's re-save dropped it: the input word `+94` to 0xFFFF and the input's UUID (the record's last sixteen bytes,
  `+185`..`+200` on a 201-byte record) zeroed. Logic's own channel-mode button moves the three width bytes and one
  byte of that UUID — Input 1's `…80 01…` to the pair Input 1-2's `…80 09…`, the word unchanged — and back
  (`width-toggle-stereo-13-0-logic`, `width-toggle-mono-13-0-logic`). `routing.fit_input` binds an audio track the
  same way after `widen_channels`, and leaves it with no input where the project holds no such input channel, as
  for a pair's second input. Logic 13.0 re-saved a track made stereo that way with every record as written but the
  Klopfgeist byte (`width-fresh-ours-resave-13-0-logic`, `test_width_toggle.py`). An aux fed by a bus keeps its bus, made
  mono and made stereo again (Logic 13.0.1, 2026-12-28, `width-aux-mono-ours-resave-13-0-1`,
  `width-aux-stereo-ours-resave-13-0-1`), and Logic changed one word of the staged writes: `+94` counts a bus after
  the device's single inputs on a mono aux and after its pairs on a stereo one, so Bus 1 is 2 and 1 on built-in audio.
  `widen_channels` ends by writing that word (`route_words.with_words`), and in a fresh write of each the aux's channel record is
  Logic's re-save's (`test_width_toggle.py`). The writer leaves the word of an aux whose record names no input by UUID.
- **The owner's sessions re-saved by 13.0** (`<key>-13-0`, `test_logic_13_0_owner.py`) read as the
  originals through every reader, with two differences: a group's `qSvE` holds every event the original had
  (12.4's re-save had dropped the members' Volume events; 13.0's keeps them), and an arrange row the original
  listed twice — the same object in two `karT` rows — is written once, Logic's own track count lower by as
  many.

The 12.x writer saves under 13.0 (2026-11-13, `<key>-13-0` for every public save the 12.4 campaign re-saved — 93
bundles, `test_logic_13_0_public_twins.py`): Logic 13.0 opened each on a copy and saved it with no change. Every
re-save reads as its source through every reader and validates clean. Past the eleven-twins set, 13.0 rewrites what a
save with inserts carries: the channel word at `OCuA +81` (0 → 2 on 32 channel records; 2 is not "has inserts" — most
channels with inserts keep 0 under both formats), the slots' view bytes (`+151`'s 0x10 cleared as 12.4 cleared it,
`+148` on a few), a channel's two trailing keyed archives (regenerated shorter — 2787/1342 B → 303/907 B on the stock
saves — or, on the add-track order save, renumbered 14/15 → 7/8 with the shown-slot word `OCuA +30`/`nCuA +61` lowered 9 → 2),
and the state of seven plug-ins: Pedalboard, ChromaVerb, Tuner, Remix FX and Beat Breaker as under 12.4, plus
Multipressor and sonible's gate (`Soni/sGat`); Space Designer's and Neutron's archives, which 12.4 restated, differ
under 13.0 in their trailing stamps alone, and Pitch Correction's comes back 4 bytes longer. The MIDI FX and utility
saves carry words in the instrument object (`ivnE +386..391`) and the multiband automation save a lane value word
(`vEuA +48..50`) that 13.0 recomputes. Nothing else moves.

The later measurement sets under 13.0.1 (2026-12-23, `<key>-13-0-1` — the stereo rows, the output strip's one-row saves,
the row-order checks, the slider grids and the AutoFilter save with Beat Sync off, 103 bundles,
`test_logic_13_0_1_measurements.py`): Logic 13.0.1 opened each on a copy and saved it with no change. Every save reads as
its source through every reader, validates clean, and every table row of its 481 slots decodes to the value Logic 12.4's
save holds (10,160 rows). A raw copy written here is set against 12.4's own save of it: 13.0.1 lays each of the 304
written values on the position 12.4 did, the midpoints included. In the records 13.0.1 adds its two (`gnnT`, `ktSU`)
and, on the lanes copy, a record per lane (7 `vEuA`); writes `MroC` 300 or 400 B longer; clears a track row's `+43` mark
and a slot's `+151` bit; writes the AutoFilter save's trailing archive 1402 → 1439 B; and fills up to four words at the
end of the Multipressor's block (payload `+428..+443`, floats no table row names, zero in 12.4's saves) on the 24
Multipressor slots of the slider saves, the output-strip saves' Multipressors keeping them zero. Nothing else moves.

**The instrument saves under 13.0.1** (2026-12-28, `test_instruments_13_0_1.py`). `instruments-many-NN-13-0-1` is Logic's save
of a project that holds the instrument channel of up to twenty Logic 12 saves, one on a track, each carried over by
`transplant` (`sources` names them); the saves with a MIDI effect or with plug-ins on other channels were opened one at a
time (`<key>-13-0-1`). No plug-in was lost of 577 saves, and every table row of the 475 in the shared projects decodes to the
source's value (32,430 rows) but where this tool had written a value between two slider positions: ES1's Glide and the
Vintage Graphic EQ's bands go to the positions Logic 12.4 put them on. In the slots, 13.0.1 clears the `+151` bit of an
open window, gives an edited slot a new 16-byte id, and changes three bytes in the head of an Audio Unit's (`+116`, `+117`,
`+146`), and the I/O plug-in's words from `+183` on gain a bit 7. Chord Trigger's Learn, a mode, is saved off. Not explained, all past the rows a table reads: words of Sculpture's state on
four saves, three of Ultrabeat's on one (each now equal to the word three before it), and one Vintage B3 save's. Alchemy's and
Sample Alchemy's states are saved shorter on one save each and are not compared past their table rows.

Logic 13.0.1's Controls view on the 13.0 twins of the stock saves, for the seven plug-ins 13.0 restates (2026-12-23,
`shown_13_0_1` on `stockfx-{amp,dr,mfx,util,eq}-{defaults,spots}-13-0`, `test_controls_13_0_1.py`): the tables decode
what the view shows on every row of Pedalboard (8), Pitch Correction (7), ChromaVerb (51), Tuner (2) and Multipressor
(53; the view's unnamed Response, Reduction and Exp. Threshold rows run band 4 first) and on 13 of Beat Breaker's 14.
Pedalboard's and the Tuner's two reads are both of the defaults, Logic's re-save having restated their moved values.
**Remix FX's seven rows and Beat Breaker's Repeat 3 do not read a moved value**: after a one-unit move the view shows 0.01
on each Remix FX row and 2 on Repeat 3, where the words those rows name hold values near zero and 0.99 — in the 12.3.1
save too. Remix FX keeps the seven moved values as floats at payload `+477`, `+505`, `+521`, `+541`, `+625`, `+4497` and
`+4501` (0.0 at the defaults, 0.01 after the move, copied 16664 B on in the compare block), a byte past the block's
four-byte grid, so no block index reads them; which is which is not measured.

A strip `strip-save` made from Audio 1 of `inserts-native-all-13-0-logic` and the patch `patch --build` made from that
strip, each installed in the user library and chosen from the channel strip's Setting menu in Logic 13.0.1 (User Channel
Strip Settings, User Patches), arrive with all eight inserts in order, each slot decoding as the source's (2026-12-23,
`strip-built-loaded-13-0-1-logic`, `patch-built-loaded-13-0-1-logic`, `test_library_loads_13_0_1.py`). Logic names the
track for the setting. The source's chain is at its defaults, so a moved value through that path is not measured.

The families the one-write sitting left (2026-11-13, `<family>-ours-13-0` and `<family>-ours-resave-13-0-logic`,
`test_logic_13_0_families.py`): nineteen writes on Logic 13.0 saves, the gate opened for the run, each re-saved by Logic
13.0 with no change; every pair reads the same through the family's readers. The families that need audio or sections
ran on `take-*-13-0-logic` — Logic 13.0's re-saves of `regions --audio` takes of synthetic files on the public twins (two
files at once: Logic's re-save rewrites the WAV copies and their file records' size and chunk words as it does for one)
— and `chains` and `retrack` on Logic 13.0's re-save of the library-setting save (`strip-reference-library-13-0-logic`).

- **As written** but for the Klopfgeist channel's `+80`, or in nothing at all: `header`, `controlbar`, `toolbar`,
  `settings --set` into a Compressor's table and into a Pro-C 2's pairs, `retrack`, `songs --breaks`; `modes` (the display
  state too) but a bit of a mode record (`+47` of an 80-byte `qSvE`) 13.0 sets, and `drums-to-midi` but two event lines of
  the region's sequence record 13.0 writes in the other order.
- **Logic completes words the writer leaves**: the count record's copy of the shown-slot word — `nCuA +61` equals
  `OCuA +30` on all 861 public Logic saves (`test_shown_mirror.py`), and `transplant`, `chains` and
  `apply-template`'s chain raised `+30` to the chain's length plus one (`shown.show_slots`) but left `+61`, which 13.0
  set (2 → 9, 3 → 4) — `show_slots` writes it too, so a fresh transplant differs from 13.0's re-save of it in the
  inserts word and the Klopfgeist byte alone (`test_logic_13_0_families.py`); the channel's `+81` (0 → 2) once Audio 1
  carries inserts (`transplant`, `apply-template`, a
  side-chained `add-plugin`); a new slot's per-plug-in token `+76` (`chains`, as on `add-plugin`'s measured appends);
  two frequencies a single-precision step under the written 8 kHz and 16 kHz on the Channel EQ `tracking-chains` makes
  from a Pro-Q 4 (Logic's slider grid, as 12.4 restated Linear Phase EQ's); on `apply-template`'s new instrument track
  the channel's `+80`/`+81`, its two trailing keyed archives regenerated shorter, a row mark, and the two new
  mixer-order rows' UUIDs re-minted (`migrate`'s too, its stack's); the piece-number word in each record `strip-silence`
  and `split-sections` cut (13.0's home for it, after the name) and, on `split-sections --to`, the destination row's
  content flags (`+2` 0x14, `+43` 0x0c), which the `--to-track` move writes too
  (`region_edit.move_to_track`), so a fresh `split-sections --to` differs in the piece numbers alone. On the quantized take Logic
  analysed the audio when it opened the copy, appended its `LGBM` beat-marker cache to the two WAV copies inside the
  package in place (800080 → 801328 B; the written bundle's files carry it too) and wrote the file records' size words
  (magic+406) and a word at magic+394 (1 → 3) for it.
- **Logic moved the key range** of the staged `tracking-chains` write that made a Pro-C 2 a Compressor beside two other
  slots, which had put it a key above the input's: the trailing keyed archives of the three channels carrying them
  moved down one key, byte for byte, and those channels' records 4 B shorter, as after `replace-plugin`
  (`test_logic_13_0_range_moves.py`). The writer's replacement keeps that save's range, so a fresh write of that case
  is 13.0's re-save of the staged one but a byte of the new Compressor's slot (`test_logic_13_0_families.py`), and 13.0
  re-saved that write as written but the byte (`tracking-chains-comp-fresh-ours-resave-13-0-logic`).

Fifteen rows opened to 2514 on this sitting (`transplant`, `chains`, `retrack`, `apply-template`, `migrate`, `header`,
`controlbar`, `toolbar`, `modes`, `settings`, `quantize-drums`, `strip-silence`, `songs`, `split-sections`,
`drums-to-midi`); `add-plugin`'s row gained the side chain.

The opened commands' other operations (2026-11-13, `<op>-ours-13-0` and `<op>-ours-resave-13-0-logic`,
`test_logic_13_0_operations.py`): a row opens its command whole, so the operations its first sentence did not cover ran
too — thirty-five writes on the public 13.0 twins, each re-saved by Logic 13.0 with no change; every pair reads the same
through its readers, and the sequence records (`qSvE`) the record comparison drops are set against each other as
payload multisets. Twelve came back byte for byte (the MIDI region, note, transform, copy and delete writes, the marker
edits and delete, the section rename, move and resize, `tempo --ramp`, `group --assign`, `send --set`, `bypass --enable`, a bypassed mid-chain insert,
`retrack --map`); the staged `tempo --set` left the later tempo event's time word stale and the staged `group
--name`/`--setting` wrote each member's three fader events as Mute, Volume, Pan where 13.0 puts Pan, Mute, Volume — words of
the sequence records 13.0 recomputed, which the writers write: `set_tempo` moves every later point's time word by the
change where the constant-tempo model (`time_word`) fits the map's stored words within a unit (`MODEL_SLACK`) — every
Logic-written map on hand, Tempo List points, ramps and the re-saved curve of `mix-03` among them; the drawn curve of
`mix-04` sits far off it and keeps its words — and
`member_events` orders a member's events Solo, Pan, Mute, Volume (`EVENT_ORDER`), the one order every Logic save on hand
fits — Solo before Pan on `group-hide-logic` and `group-solo-logic`, Pan before Mute before Volume on this re-save, Solo
never seen beside Mute or Volume — so a fresh write of either is 13.0's re-save byte for byte
(`TheWritersWriteWhatLogicCompletedTest`); `modes`
leaves a bit of a mode record (`+47`); most of the rest differ in the Klopfgeist byte, a row's cleared mark or a
re-minted mixer-order row UUID. What 13.0 completed past that and the writers write: the send record's class word — 68
on every 2514 save on hand where the 12.x template carries 72 — after `send --add`, taken from the project's format
(`SEND_CLASS_BY_FORMAT`), so a fresh `--add` differs from 13.0's re-save in the UUIDs it mints, the mixer-order row UUID
13.0 re-mints and the Klopfgeist byte alone; the deleted section's text record after `arrangement --delete` and `--fill`,
which `delete_section` drops — a fresh `--delete` comes back byte for byte, a fresh `--fill` after a delete differs in the
new section's text-record slot alone (it takes the freed slot where the staged write, keeping the orphan, took the next).
What 13.0 re-lays that the writers leave: the lane's sentinel record and the channel's static volume
(`OCuA +85`/`+119`) after `automation --copy`; the emptied lane's record dropped after `automation --clear`; meter words in the track's object after a key
and meter change (`+230`..`+233`, `+318`, `+319`); the pattern channel's — the Klopfgeist's — `+81`, its trailing archives regenerated and
three bytes of the cloned instrument slot after `add-track --instrument`; each member's `+81` after a stack insert; on
`stacks --convert`, an object word (`+63`) set and the summing header's selected flag and `+43` mark cleared — Logic's own
summing headers carry the flag beside a row bit at `+40` (0x40) the writer does not set, undecoded; and after `send
--remove` of a channel's two sends on a key-3 project, the slot base lowered to 2 on every channel record (`+28`, the
count record's `+60`), two channel records 4 B shorter and the archives down a key. That one the writer makes itself on a
13.0 save (`slotkeys.settle_base`): the base is one past the most sends any channel carries, never under 2, on every public Logic
12 and 13.0 save (`test_slot_base_rule.py`) — there it is two past the highest send key as well, and where the
sends left skip a key the two part, so the writer leaves the base (`slotkeys.sends_unbroken`) — and a fresh `send --remove` is 13.0's re-save of the staged write record for record
(`test_logic_13_0_operations.py`), which 13.0 re-saved as written (`send-remove-fresh-ours-resave-13-0-logic`). No Logic 12
save shows a removal; two 12.3.1 projects written with the base lowered, from 3 and from 4 to 2, were opened and saved by
Logic 13.0 with the base and every keyed record as written (`send-remove-12-ours-resave-13-0-logic`,
`send-remove-three-ours-resave-13-0-logic`, `test_logic_13_0_fresh.py`), so the writer moves a 12.x project too. No save
shows the base lowered from 4 to 3.
A staged corpus bundle's recorded audio path is scrubbed, so a write on one opens in Logic with the audio skipped and
its file records' present and chunk words cleared: the write whose input holds audio (`arrangement --fill`) ran on the
unscrubbed scratch copy of its save instead. `quantize-drums --bars` is not measured apart on 13.0.

### Instrument outputs — an aux fed by a software instrument's extra output

Measured on two saves (2026-09-05) against the projects of the template's lineage: the aux's
channel carries `+95` = 1 and at `+94` a source id Logic hands out in order, starting at the
project's mono input count (Logic renumbers them on load, so a written id only has to be
unique); the input UUID in the tail stays zero. Under the aux sits one 68-byte `UCuA` at the key
just below the channel's 192-byte state record (12 in the template):

| offset | meaning |
|---|---|
| `+0` | u32 72, the class word sends carry too |
| `+15` | the output's index in the plugin's list (Addictive Drums: 3 = "D 5", 11 = "13-14", 12 = "15-16") |
| `+22` | u16 the instrument's number less one (Inst 9 -> 8) |
| `+24` | three reversed fourccs: manufacturer, type, subtype (`xlnA` `aumu` `xAD2`) |
| `+36` | the output's name, NUL-padded to 16 bytes |
| `+52` | a fresh v1 UUID |

The instrument's own records do not change. A stereo output made Logic widen the aux (`+78`,
`+123`); a mono one did not. `services/mixer/instout.py` reads, binds and unbinds; `apply-template`
carries the template's bindings onto the paired instrument (`instout` op). Logic's re-save
kept all three bindings with the row list unchanged.

Bus-fed auxes carry a source id at `+94` as well (`+95` = 0), and Logic restores the bus from it
when only the tail UUID is cleared; **No Input** on an aux is `+94` = `+95` = 0xFF (measured
2026-09-05) — zeroes read back as `Input 1-2`, the live input pair. `set_input(owner, None)`
writes the No Input bytes on an aux, and the `return` op that silences a legacy return goes
through it.

### Strip references, per channel

`logic retrack PROJECT --out DIR --channel 'Audio 5=Rack 1.cst'` (repeatable) repoints one
channel's reference and keeps its folder; `--map` stays the project-wide name-to-name form,
which refuses when one name would have to become two strips. Confirmed 2026-09-06: seven
references repointed on the Tracking template showed on the mixer's Setting buttons and Logic's
re-save kept them byte for byte.

The record itself (`strip-reference-library-logic`: a library setting loaded through the inspector
strip's Setting menu, Logic 12.4, 2026-11-04; every reference record on hand agrees but for the
176-byte v2 records of an old backup's format): 192 bytes at `UCuA` v5, keyed at the property key.

| offset | meaning |
|---|---|
| `+0` | u32 196, the class word |
| `+4` | u32 5 |
| `+10` | u16 `0x1235` |
| `+14` | u16 0, `0xfffe` on some older records — not decoded |
| `+16` | the file name with its `.cst`, NUL-padded to `+80` |
| `+80` | the library folder's name, NUL-padded |
| `+154` | u16, the same for one setting across saves, 0 on older records — not decoded |
| `+176` | a version-1 UUID |

Loading a setting onto a track still named for its channel renames the track to the setting, and
Reset Channel Strip in the same menu (`strip-reference-reset-logic`, Logic 13.0) takes every keyed
record of the channel away — the reference, the slots and both Smart Controls archives — with their
key flags, sets the channel record's `+80` from 4 to 0 and names the track for its channel again.

**No strip named** is no record at the property key and that key's flag at 0, or a record there with an empty name:
Logic writes both. In the first the slots and the archives keep their keys. Bit 4 of the channel record's `+80` marks a
loaded setting — on in the public saves with a `.cst` loaded, off in those with neither setting nor patch — but in a
song that has been worked on it stands apart from the record: a channel can hold either without the other.
`clear_reference` takes the record and its flag away and leaves the bit as the template's channel holds it
(`apply-template`, `migrate`), only where that channel's chain is replaced in the same run; a loaded patch's name stays.
A copy with one cleared has not been opened in Logic.

A synthetic record with a zero head and no UUID opened as "Project may be damaged"; the chains
command test clones Logic's record and renames it (`retrack_channels`).

### Sends — `UCuA` keys 0-2

76-byte payload, sitting right after the channel's `OCuA` in key order, before the plugin
slots (key 4+). 78 sends across three Logic 12.3.1 saves:

| offset | meaning |
|---|---|
| `+0` | u32 class word: 72 on every 12.x save (header v5, the only version on hand), 68 on every Logic 13.0 save (2026-11-13); a written send takes the project format's (`SEND_CLASS_BY_FORMAT`) |
| `+4` | slot: `key << 16` |
| `+8` | u16, 0 or 4 — not decoded |
| `+16` | 1 in **Post Pan** mode (Logic's default), 0 in the other two |
| `+17` | the send level's 0-127 position (a new send is 0; Logic's knob dragged twice on a blank project: 0 → 11 → 34, 2026-09-12) |
| `+18` | 1 in **Pre Fader** mode; Post Fader is `+16` and `+18` both 0 |
| `+19` | 1 when the send is **bypassed** |
| `+22` | u16, 4 with **Independent Pan** on |
| `+24..27` | the exact level, u32 LE in 8.24 fixed point — the same word the channel fader keeps at `+116`; its top byte is `+17` again |
| `+20` | u16 destination as **bus number + the project's mono input count - 1** (32 inputs: 46 -> Bus 15, the B 15 the mixer shows; a 20-input song writes Bus 10 as 29) |
| `+44` | the send's own instance UUID (v1), distinct on all 78 |
| `+60` | the destination **`Bus N` channel's own UUID** (78/78) — the bus is named twice |

**The level in dB.** `dB = 40 · log10(position / 90)`: position 0 is −∞, 90 is 0 dB and the
top, 127, is 5.98, which Logic shows as 6.0. Logic's send knob reports the level word as its
accessibility value and the dB beside it; walked one stop at a time it gave 265 stops, every one
on that law within the display's rounding (2026-10-02). Logic shows a send's level rounded
*down* to the tenth, and the knob's own stops sit about 200 units above each mark — 0 dB is
saved as position 90 plus 256 units (`send-level-0db-logic`). A send written exactly on a mark
read 0.1 dB low in Logic (−10.1 for −10.0); written 256 units above, Logic's knobs showed −10.0
and 3.0 and its save kept both records byte for byte (`send-set-ours`, `-resave-logic`). The
mode, bypass and pan bytes are one save each on one send (`send-mode-*`, `send-bypass-logic`,
`send-independent-pan-logic`). `+8` is still not decoded: it is 4 on half the sends in the
mixes on hand and 0 on every send of a blank-born project, whatever its mode.

The channel's own `OCuA` mirrors every satellite: from `+132`, one u32 per record key (sends
0-2 at `+132/+136/+140`, plugin slots from key 4 at `+148`, the reference and the rest after),
1 exactly when a `UCuA` with that key exists under the owner — every word on the Logic files
measured, no exception. **`+26` is the flag-word count and sizes the record**: payload = 201 +
4 x `+26` on every version-7 channel record on hand (a 201-byte stub has no flag
words; the 20 zero bytes, one byte and three UUIDs after the flags never move). A flag left
set for a missing record is a file Logic refuses to open (measured 2026-09-04: slots removed
without their flags), and so is a record shorter than its `+26` says (measured the same day:
chains landed on 201-byte stubs grown the wrong way); a record without its flag it
tolerates. `services/stream/keyflags.py` syncs the flags at the end of every satellite write and
grows a stub in front of its tail when a key needs it.

Two Logic re-saves (`02 -> 03`, `02 -> 07`) left every send byte-identical. `services/mixer/sends.py`
reads them; `services/mixer/sends_write.py` adds, copies and removes them — a new send is a clone of
one the project already carries (`+8` copied, never synthesised), with a fresh `+44` and the
target bus's UUID at `+60`; `logic send --add/--copy/--remove` drives it. An added send's level,
mode, bypass and Independent Pan (`+16..+19`, `+22` bit 2, `+24`) are the ones asked for, else
those of the send Logic adds: its second send, beside one at -16.8 dB, came in at -∞, post pan
and on (`send-two-base-3-logic`), the packaged blank-project send's values. A copy keeps its
source's.
**Confirmed in Logic 12.3.1 on 2026-09-02:** the added send showed on the strip.

### Row selection marks — `karT`, measured 2026-09-13

Logic's own saves mark the selected arrange row twice: `+76` bit 5 (0x20) and `+79` bit 6
(0x40) of the 94-byte row; a fresh project's three tracks all carry both ("3 selected"), and a
header click moves both to the clicked row. Logic clears the `+79` mark on any row it loads
from one of our files and keeps `+76`, so a written selection does not survive a load: what
Logic reads it from is still open.

### MIDI regions — the region entry and its events (`logic midi`, measured 2026-09-13/15)

A region is an 80-byte entry in the song container's `qSvE` (`regions.py` has the row and
object fields): `+4` its start tick with bar 1 at 34560 (the automation root folders sit at
34560; a one-bar region placed at 3 1 1 1 reads 42240), `+12` bit 0 Mute, bit 4 (0x10) on an audio region or a take folder whose
track is switched off (Logic 13.0's saves of the owner's sessions, `mix-01-13-0` among them, 2026-11-13, where the audio region's record has its Mute bit too; not
checked on MIDI regions), `+13` bit 1 Loop
(bit 0 marks the entry Logic last edited and clears when another is edited; bit 2 is a MIDI
region's Clip Length, not read), `+15` bit 4 flex / bit 7 selected, `+28` the loop length — `0x3fffffff`
unlooped, the region's length in ticks when looped (an audio entry read 960000 for a one-beat
region: ticks times 1000, one measurement), `+32` the slot of its own sequence triple. The
triple's `qeSM` carries the region name at `+16` (u16 byte length, UTF-8, padded to even —
`Pad — é` as Logic wrote it), and past the padded name: `+60` the length in ticks, `+76` bit 1
the loop flag again, `+224` the start in ticks from bar 1 (11520 at bar 4), and `+4` the offset
in ticks the region plays its sequence from, with bit 7 of `+8` set: a split's second piece
keeps every event of the parent and starts at the cut (A10: 960). A start trim rewrites every
event's tick instead and keeps the notes' absolute time. The region's `qSvE` is an event list
(`events.py`), ticks relative to the sequence with 38400 at the region's start less that offset:

| line | layout |
|---|---|
| note `0x9c` | `+11` velocity, `+12` pitch; a `0x89` continuation follows with `+12` u32 length in ticks |
| controller `0xBc` | `+11` value, `+12` number; a `0xBB` continuation follows |
| program change `0xCc` | `+12` program |
| pitch bend `0xEc` | `+12` LSB, `+11` MSB (0x40 at centre) |

`c` is the channel less one. `+15` bit 7 marks the selected event on every sequence — sections,
notes, region entries alike — set on the one just made and cleared by a click elsewhere.
Logic files events by tick, and at one tick program change, controller, notes, pitch bend.
A MIDI split (Logic's, A10) adds the piece's triple right after the parent's with the next free
slot and id, the parent's length cut to the split and the piece's to the rest.

Logic 13.0 files one key signature event in each Drummer region it generates
(`drummer-20-acoustic-13-0-logic`, twenty acoustic drummers on a blank project, Logic 13.0, 2026-11-30;
twenty of twenty): type `0x32` with the Signature track's own bytes for C major — head `+12` 7, one
all-zero `0x88` line — at tick 38400, filed before the notes at that tick, or third after two notes a
few ticks earlier (Punk Rock, Garage Rock). No other region sequence in the public corpus holds one.
`midi.read_midi` reads such a region, leaves the event out of its events and marks the region
(`key_event`); a sequence with two, or with any other event that is not MIDI, is not read.
Held against Logic's own MIDI export of the project (all tracks, 480 a quarter, starting one 4/4 bar
before bar 1): every region has the export's notes in number, pitch and velocity, and each onset is
the project tick halved and rounded up, or one below that — 125 of the 2,582 notes, with no byte of
the note event telling them apart; the rule is not read. No edit of such a region has been re-saved
by Logic, and the writers refuse one (`midi.require_no_key_event`).

### `.patch` bundles (`logic patch`)

A Library patch is a folder: `nodes.plistZ` names the nodes, and each node folder holds
`base.plistZ` (the channel's settings — name, strip file, volume, pan, mute, solo, width, input
and output — as `Channel_*` keys), `mappings.plistZ` and `uidata.plistZ` (Smart Controls) and the
channel's `.cst`. Each `.plistZ` is a zlib-compressed `NSKeyedArchiver` plist (`$top` keys point
into `$objects` by `CF$UID`). The older shape is a plain `data.plist` with the same channel keys
beside `#Root.cst`. Read on Logic's own default patches, 2026-09-13; `--build` writes the older
shape from a `.cst`.

One change per Library save on the eight-insert project (2026-09-16, `patch-c14…c18`): a fader step
changes only the channel record's fader bytes in `#Root.cst` (the same offsets as a project's
`OCuA`, so the reader now reports the fader and pan bytes); an insert adds the slot record and grows
the channel record by four bytes; a send adds a key-0 record like a project's. Saving with a summing
stack's header selected writes the Aux strip as `#Root.cst`, one `.cst` per member and four channels
in `data.plist`. A Library save also renames the track and its strip to the patch's name.

### Audio files and regions (`logic regions`, measured 2026-09-13/15)

An import adds an `lFuA` file record and a `gRuA` region record directly before the first `lytS`,
both carrying the same slot word in their header (`+10`, four times the import's ordinal), and a
type-0x24 entry in the song container whose `+44` word is that slot. A split (A04) adds a second
`gRuA` right after the parent's with the same slot and the piece's number in the header owner
(`+14`), and an entry with that number at `+40`: entry `(+44, +40)` pairs with record `(slot,
owner)` and the file is the record with the entry's slot, on every project on hand with audio
(earlier the entries were ranked onto the records by counter order, which mispaired every region
after a split). The file record: `+8` u16 the name's length in UTF-16 units, `+10` the name in
UTF-16 LE (`v040-é.wav` in the NFD form the file system keeps, `🥁` as a surrogate pair), then
`LFUA`; from that magic `+7` u8 1 on the newest import only, `+138` the audio folder's path in a
256-byte NUL-padded buffer (`Audio Files`; the project's own folder and `Audio Files`, relative to the folder above it;
a full path; or one from `~/`), `+400` u8 channels, `+406` u32 file size, `+456` the format as a reversed four-CC
(`EVAW`), `+464` u32 data offset, `+468` u32 frames, `+476` u32 sample rate, `+480` u16 channels, `+482` u16 bits,
`+395` u8 how Logic made the file (*Which files are used*, below), `+508` u32 the number of region records on the file
(every file record on hand but one agrees; Logic loads that many, so a split's second piece with the count left at 1 was
dropped), `+512` u32 ord (1-based), `+518` u32 link — the next file's word, `0xFFFFFFFF` on the last — the file as Logic
stored it, converted to the project's rate on import. The region record: `+5` bit 1 Mute (mirrored by the entry's `+12`
bit 0), `+6` u32 the region's first frame within the file (22050 after a one-beat start trim at 120 bpm), `+22` u32 its
length in frames, `+38` u8 1 on the record Logic last touched and 253 on that of a Smart Tempo downmix, `+42` u64 a time
in 100 ns on the clock of the region's UUID, `+74` the name (u16 byte length, UTF-8 — `Snare 🥁` — padded to an even
length), a v1 UUID 47 bytes before its end followed by `ffffffff`. An import clears the selected bit (`+15` bit 7) on
every other song-container entry. Logic's first import writes one kind-0x0b entry directly before the 0x0c run in each
`gnoS` stride (24- and 16-byte); each later import appends one after it, valued four times the ordinal. Measured on
Logic's first, second and third imports onto one blank-born project (2026-09-13) and its move, trim, split, mute,
rename, loop, fade and further imports on the `regions-a*` goldens (2026-09-15). Logic's own mixes and legacy saves hold
more `gRuA` records than type-0x24 entries and more `gRuA` than `lFuA`: records no entry names are kept, never paired. A
split also gave the registry a blank kind-0x17 pair for the next free sequence slot (the next MIDI region took the slot
after it) and a blank kind-0x1e pair keyed by the parent's slot, which Logic dropped on its next load; the record's
split-link word, 11 bytes from its end (it follows the name, so its offset from the start moves with the name's length),
read `ffffffff` on the parent and 1 on the piece for a few saves. Logic's re-save of a copy kept those words as written,
a piece of a piece's `ffffff01` (byte 1 over its parent's `ffffffff`) included (`arrangement-gaps-resave`), and its own
later save of a set reads 0 on every record (`live-set-pieces`, 2026-10-27): the word is transient. A piece's is written
as the u32 1, Logic's own for a fresh piece; a piece of a piece written so has not been re-saved. `regions --split`
writes all of that; Logic's re-save kept the piece once the file's region count was raised, and dropped it when the
count alone was left at 1. A recorded project's registry held no kind-0x1e run at all, and Logic's own splits of it,
read across two of its backups, added none (2026-10-25): the pair is written only where a run exists. The piece number
at the entry's `+40` is a u16, not a byte: Logic 12.4's own save of a live set (a 10.8.1 project it converted) holds
audio entries numbered well past 255, every one pairing with its record when read so, `+42..43` zero throughout
(2026-10-25). Its song container's first entry runs 96 bytes: a fifth 16-byte row whose byte 7 reads `0xbe`. Every row
of an entry past its first carries bit 7 at byte 7 (`0x89`, `0xbc`, `0x8a`, `0x89` on the four of an 80-byte entry), so
`entry_blocks` takes such a row, when it is no flex marker block, as the entry's own — on every container on hand,
flexed ones included. The writers move entries 80 bytes at a time, so the integrity gate refuses a write that changes a
container holding such an entry, or that leaves an entry so (`live-set-pieces`, 2026-11-02).

**A region on another track** is the entry's `+16` (track object) and `+20` (row) and nothing else:
Logic 12.4's own drag of a split piece onto another track left its `gRuA` untouched, the entry
differing from a piece left behind at the tick, those two words and the piece number alone
(`vocal-pieces-moved-logic`, 2026-10-25); `regions --to-track` writes the two. Both tracks shared a
colour, so whether Logic recolours a moved region is unmeasured.

**Fades** live in the entry's last sixteen bytes (`fades.py`): `+65` u8 Fade-In type (0 In, 1 Speed
Up), `+67` u8 Fade-Out type (0 or 3 Out, 4 X, 5 EqP, 6 X S — Logic wrote 3 for Out on a region that
had a crossfade), `+72` u16 Fade-Out ms, `+75` u8 its curve, `+76` u16 Fade-In ms, `+79` u8 its
curve (-99..99 as the inspector shows). A **crossfade** is the underneath region's fade-out: a drag
under Drag: X-Fade that overlapped two regions wrote 0x20 at `+66` of the region underneath (the
fade-out side) and 0x80 at `+66` of the one dragged over it, the overlap in ms at `+72`, the type at
`+67` and the curve reset at `+75`; dragging the crossfade's edge changed `+72` (500 -> 563) and
`+68` (f9 -> da -> c1 across edits, no formula found: kept as found), and the regions moved apart
keep every byte. **A split** of a faded region (Edit > Split > Regions at Playhead, 2026-10-28, `regions-c01`/`c02`)
moved the fade-out's `+72..+75` to the piece and zeroed them on the parent, left `+65`/`+67` on both, gave
the piece no fade-in, and moved the selection (`+15` bit 7) from the parent to the piece; it also set
`+14` bit 5 on the parent, not read. Logic's re-save of `regions --split` on the same base
(`regions-c03`) kept both entries; it set the piece record's payload `+130` to 1, which Logic's own
split writes 0. Logic 12.4's re-saves of `strip-silence` and `split-sections` copies (`writers-a01-strip-silence-ours-resave-logic`,
`writers-a03-split-sections-ours-resave-logic`, 2026-10-30) set it on every piece to the record's header owner, the piece number (1, 2, 3),
and kept every other byte of each entry and record but the time and UUID. A region crossfaded at its start splits as Logic's own did (`regions-c04-crossfade-split-logic`, Logic 13.0): the
crossfade stays on the parent, the piece gets none and takes the edited and selected bits, the partner is untouched; one crossfaded at its end is refused, unmeasured. **The inspector's parameters** (`region_params.py`, 2026-09-15, the `regions-b*`
goldens): Gain as whole dB in `+52` i8 and signed tenths in `+48` bits 0-4 (-1.7 dB
is -1 and -7; the names `gain-plus-3` to `gain-minus-17` count tenths), Reverse `+48` bit 5, Fine Tune `+50` i8 cents, Transpose `+53` i8 semitones, Delay
`+60` i32 ticks. Transpose on an unflexed region made Logic switch the track to Flex Pitch (two 0xAA
blocks after the entry, `+48` bit 7, `+15` bit 5 on every audio entry, the channel's flex bytes);
the Reverse row is disabled on a flexed region. More rows, Logic 13.0.1, one
change a save (2026-12-28, `regions-c01-gain-plus-3-13-0-1-logic` to `regions-c10-gate-50-13-0-1-logic`,
`test_region_inspector.py`): the Gain field ends at exactly 30.0 dB, and 2.55 typed into it is
stored as 2.6 (`regions-c30-gain-2-55-typed-13-0-1-logic`, 2026-12-30); Fade-Out's
Slow Down is `+64` 1; and on a MIDI region Clip Length is `+13` bit 2 (cleared when off), Velocity Offset `+52` i8 (the byte an
audio region's whole-dB gain has), Dynamics `+49` (6 at 100%, 2 at 50%) and Gate Time `+54` (6 at 100%, 2 at 50%), the
other values of the last two unmeasured. The control bar's Solo sets `+12` bit 1 on every region it silences and nothing on the one soloed. Lock
SMPTE Position adds a 16-byte event of type 0x40 after the region's entry, 0xBE at its `+7`; its bytes `+1` to `+3` are not decoded. A muted
note has bit 4 of its own event's `+15` set (`midi-c11-note-muted-13-0-1-logic`). `regions` and `midi` list all of these but Clip Length, a
Dynamics or Gate Time of another value as `?`; none is written. The solo and the lock are read on audio regions alone, where they
were measured; `live-set-pieces` has a type 0 row with the same 0xBE after its first entry, which is no lock. **Colour** is a
palette index, the `gRuA` payload
`+3` for an audio region and the ninth byte past the padded name of a MIDI region's `qeSM`; a region
born on a track carries the track's index, and the Color window's swatch k writes 24 + k (12 -> 36,
40 -> 64).

### Which files are used (`logic files`, read 2026-12-22)

A file is used when an audio entry of any sequence names its slot, not only the song container's. Two other
sequences hold them: a take folder's (below), and one named `Track Alternatives`, which every save has.
It is empty but in three public saves (`regions-b29-underneath-moved-bar-2-logic`, `-b31-`, `-b32-`), where
it holds a row naming Audio 3 and three audio entries with region records of their own: the regions of a
track alternative that is not showing, read from the name, since no save switches one. The file record's
count of regions (`+508` past the magic) does not tell: it counts region records, and those stay when the
region is taken off its track.

Logic writes its own answer into each save. `Alternatives/NNN/MetaData.plist` names the audio files that were on
disk at that moment, the ones in use in `AudioFiles` and the rest in `UnusedAudioFiles`; one it could not find is
in neither, and a copy written by this tool keeps the lists of the save it came from. They split the files as the
entries do, a take or a muted region being a use, with one exception: Smart Tempo's downmix of a multitrack set,
which no entry places and Logic lists as in use (`tracking-convert-before`, `-resave-logic`). Its file record says
so: the u8 at `+395` past the magic is 1, with the set's number in the u16 at `+398`, where a file Logic rendered
from regions reads 2 (a bounce in place, `arrangement-gaps-resave`) and any other 0.

Logic 13.0.1 shows the split one step a save (`files-a01-base-13-0-1-logic` to `files-a03-clean-13-0-1-logic`,
2026-12-23): a file whose one region is deleted moves to `UnusedAudioFiles`, and one that only a muted region
plays stays in `AudioFiles`. File > Project Management > Clean Up with Delete Unused Audio Files listed that
one file, and the save after it names the file in neither list and holds no record of it. In that dialog
Delete Unused Audio Files ticks Delete Unreferenced Audio Files and Delete Backups with it. A comp flattened
and merged leaves its takes' files in `UnusedAudioFiles` the same way (`takes-a09-merge-13-0-1-logic`). On two of the
owner's songs with their audio beside them, the window listed for Delete Unused Audio Files the files no region on a track
plays and no take folder holds, with the files in the audio folders that no record names, and for Delete Unreferenced
Audio Files alone the second kind only; a file that only a muted region plays was in neither list (2026-12-23, each
list read and cancelled; the `clean_up_13_0_1` fact of `mix-01` and `mix-03`).

**What Clean Up changes, record by record** is at the head of `services/regions/audio_remove.py`. The other files keep
their slots and their numbers (u16 at `+512` past the magic), so both have gaps after; the chain (u32 at `+518`: the slot of the next file by number, ffffffff on the last) closes over the
file that went. In every save with audio the registry's kind-0x0b pair of a slot is filled just when the slot has a
file. `files --clean` writes the same records for the same file (`services/project/audio_clean.py` holds what goes from
the disk); Logic 13.0.1 opened its copy and saved it record for record as written, nothing rewritten outside what every
save rewrites (`files-clean-ours-resave-13-0-1`, 2026-12-23).

### Take folders (`logic takes`, read 2026-12-22; Logic 13.0.1's own steps 2026-12-23)

A take folder is a sequence of its own, placed on its track by an entry of the MIDI regions' type, 0x20
(`+4` its start, `+16` the track object, `+20` the arrange row, `+32` the slot of its triple). The triple
is laid out as the song's own: a `qeSM` with the folder's name at `+16`, one 58-byte `karT` row per lane (56 in a
format-2000 save), and a `qSvE` of the lanes' audio entries. Every lane's row names the folder's own track at `+8`, and
the `qeSM` counts them in the word the song's counts its tracks in, 269 bytes from its end, 60 a row (a format-2000
save's headers are five bytes shorter and hold neither count there).

A lane's entry is the song container's type-0x24 entry with two differences: `+4` counts from the folder's
start, at 34560, and `+20` is the lane, 1-based. It pairs with its region record by `(+44, +40)` like any
other, and no two lanes, nor a lane and a region on the tracks, name one record. **The lane that plays** is
marked twice: its row has bit 0x08000000 of `+0` clear and 0x0c at `+43` (the bit set and 0 on every other
row), and its entries have 0 at `+12` (0x10 on every other lane's). One lane is marked so in each folder. The region
records of every other lane carry their own Mute bit (`+5` bit 1), in every folder read. The playing lane's do not in any
save of Logic 13.0.1's; some of the owner's Logic 12 saves have it there too, and 13.0.1's re-save cleared it
(`takes-tracked-mix-ours-resave-13-0-1`), 13.0's did not (`mix-01-13-0`).

**A comp is a lane.** It plays pieces numbered 1 and up of the files whose pieces 0 are the takes on the
folder's other lanes, each starting where the one before ends, through tempo changes too; Logic 13.0.1's
below plays three.

**Logic 13.0.1's own steps, one save each** (`takes-a01-base-13-0-1-logic` to `takes-a09-merge-13-0-1-logic`,
2026-12-23). Pack Take Folder on two regions at one position on two tracks makes a folder on the first track,
a lane each, the second playing; Select Next Take makes the first play. A comp
swiped over the second bar of the take that does not play is a third lane, `Comp A`, of three regions: the
first take's piece 1, the other's piece 1 and the first's piece 2, each starting where the one before ends
and as far into its file as it is into the folder. Flatten leaves those three regions on the track, each
named `<folder>: Comp A`, and no folder. Unpack to Independent Tracks leaves the same three and puts each
take whole on a new track, named `<folder>: <take>`. Flatten and Merge leaves one region of a new file,
`<folder> - Comp A.wav`, and Logic lists the takes' files as unused. Two regions that follow each other on
one track pack into a folder of one lane, which plays, and flatten back to two regions named for the folder
and the last of them. Logic's window named the folder `Audio 1: 2 - take-a` with the take playing and
`Audio 1: 2 - Comp A` with the comp.

**Choosing what plays, and unpacking** (Logic 13.0.1, 2026-12-28, one step a save, `test_take_choice.py`). A choice in
the folder's own menu moves the marks above and nothing else of the folder's: the two lanes' rows, their entries' `+12`
and their region records' Mute bit, from a comp to a take and back (`takes-b01-comp-to-take-13-0-1-logic`,
`takes-b02-take-to-comp-13-0-1-logic`) and among four lanes (`takes-b03-three-tracks-packed-13-0-1-logic` to
`takes-b05-first-lane-13-0-1-logic`). An entry's `+15` holds the selection: 0x81 on a take just chosen, 0x01 on it
once another is, 0 on a comp either way. Three tracks packed together, one of them with two regions in a row, make a
lane a track and a comp of the two regions, which plays.
`takes --play` (`services/regions/take_play.py`) writes those marks and the time at `+42` of the two lanes' region
records, which Logic sets too, and leaves the selection and the registry as they are; every other record equals Logic's
(`tests/goldens/test_take_play.py`).

Unpack to Independent Tracks leaves what played on the folder's track, a plain take as well as a comp, and puts each
other lane on a new track under it, in lane order (`takes-b06-unpack-take-13-0-1-logic`). The form that
mutes the inactive ones sets the Mute of those regions, not of their tracks (`takes-b07-unpack-take-mute-13-0-1-logic`,
`takes-b08-unpack-comp-mute-13-0-1-logic`). A new track takes the folder's track's plug-ins with their settings, sends,
level, pan and stack, and neither its name nor its color: `Audio 4` at the default color beside `Lead`
(`takes-b09-dressed-unpack-13-0-1-logic`, from `takes-dressed-ours-resave-13-0-1`). It takes the input and the output too,
a bus included, and does not join the group the folder's track is in (`takes-c28-dressed-routed-unpack-13-0-1-logic`,
`test_take_unpack_routed.py`). Each region is named for the folder and its take, `Audio 1: take-b`.
`takes --unpack` (`orchestrators/take_unpack.py`) makes each track as `add-track --duplicate` does, under its channel's name, in color
16 and in no group, and writes the entries and region records as those saves have them (`services/regions/take_spread.py`);
its default is the form that mutes. A folder stack's number at `+110` of a new track's strip is 0 in Logic's two saves with one, where every
other strip in a folder has it; the copy has it on the new one too (`tests/goldens/test_take_unpack.py`), and Logic 13.0.1's save
of the copy keeps it (`takes-unpack-dressed-ours-resave-13-0-1`). The kind byte `ivnE +154` of a new track is the folder's track's
here, 0x80 from a take and 0x84 from a comp, and Logic's save keeps it (`takes-unpack-take-ours-resave-13-0-1`,
`takes-unpack-comp-ours-resave-13-0-1`); Logic's own unpack has 0 (`takes-b06-unpack-take-13-0-1-logic` to
`takes-b09-dressed-unpack-13-0-1-logic`, `takes-a08-unpack-13-0-1-logic`). A new track is switched off, or hidden, where the
folder's track is, and Logic 13.0.1's save keeps it so (`takes-unpack-off-ours-resave-13-0-1`, 2026-12-30); Logic's own Unpack
leaves it on and shown (`takes-b12-off-unpack-13-0-1-logic`, `takes-b13-off-unpack-mute-13-0-1-logic`,
`test_take_unpack_off.py`). On a track that is off, `--unpack` gives each
region what Logic's saves have there, 0x10 at its entry's `+12` and the Mute of its record, which Logic adds to a copy written
without them (`takes-unpack-off-unmarked-ours-resave-13-0-1`). Switching the track on in Logic takes 0x10 away and leaves a muted
region its Mute (`takes-b14-off-moved-track-on-13-0-1-logic`, `takes-b15-off-sound-moved-track-on-13-0-1-logic`). The folder's own
entry has 0x10 on a track that is off (`takes-b10-folder-off-13-0-1-logic`). Where the folder's track has a channel strip setting, Logic
names each new track for the setting (`mix-01-unpack-five-13-0-1-logic`); this names it for its channel.
On a track that is off `--play` clears the record's Mute on the lane that plays, and Logic's save sets it again.

A take recorded in the folder has the folder's name, and its own number at `+4` of its region record; the pieces of a comp
have the number of the take they are cut from. A packed region has one too (`takes-a02-packed-13-0-1-logic`: 2, 1), and Logic's unpack
sets it to 0. Logic's Unpack names a take `Take N` by that number (`mix-01-unpack-five-13-0-1-logic`, 2026-12-30), as
`services/regions/take_names.py` does. For a flatten it counts from the last take lane up, which no save of Logic's own shows.

The layout was read from sessions recorded with takes in Logic 12 and Logic 12.4's and 13.0's re-saves of
them (the owner's keys with a `take_folders` fact: `takes-tracked`, `mix-01`, `mix-03`, `meter-song` and
their re-saves), and the nine saves above read by it. A folder's length is in its `qeSM` where a MIDI region's
is (`midi_write.LENGTH_AFTER_NAME`), and is the end of its longest lane in every folder read at one tempo; the placing
entry's `+28` is the 0x3fffffff of a region that does not loop. That entry's `+12` is 0x10 where the folder's track is switched
off. Unread: its Mute, a folder holding several comps, MIDI takes, and which name Logic's
menu gives a lane.

**What Flatten changes, record by record** is in the tables at the head of `services/regions/take_flatten.py` and `take_lift.py`, read from the
`-a04` to `-a05` and `-a06` to `-a07` pairs. The takes that do not play keep their region records, with no entry; the
folder's own `qeSM`, rows and `qSvE` go and its slot is blanked in the registry. The song's `qeSM` holds the selection
too: 87 bytes before its end the number of regions selected, 107 before it the slot of the selected region that has a
sequence, 99 to 75 before it words that change with the selection alone. `takes --flatten` writes the same records but
for the empty automation sequence Logic gives a comp's pieces. Logic 13.0.1 opened a copy of each and saved it without
adding that sequence, every record ours but the flattened track's row, whose mark at `+43` lost bit 0x40; on the row
flattened it wrote one bar's regions in another order in their sequence. Its save of its own Flatten did both
(`takes-flatten-comp-ours-resave-13-0-1`, `takes-flatten-row-ours-resave-13-0-1`, `takes-a07-row-flatten-resave-13-0-1`,
2026-12-23, one open each).

### Marker track (`logic markers`, measured 2026-09-15)

The marker track is a sequence triple every blank-born project carries empty: the triple right
after the one whose events are type 0x11, its `qeSM` a copy of the arrangement section
sequence's named for the Marker Set (`Untitled`), slot 4. A marker is a 48-byte 0x12 event
exactly like a section's (`markers.py`): head tick, data line with its `qSxT` text slot at +0
(the lowest free multiple of 4 among the text records, 12 and 16 after two sections), 0 at +8,
the length at +12 — 1 on every marker Logic made, shown as ∞ (to the next marker) — and a third
`0x88` line. Names are RTF text records (`Marker ##` numbers itself). A rename rewrites the
RTF, a move the head tick, a delete removes the event and its record; Logic's first marker also
rewrote 4.6 KB of the registry and added an empty triple after the marker track, which ours does
not. `arrangement --add` and `markers --add` share the pieces (`arrangement_write.py`).

### The automation mode and a curve's switch (Logic 13.0.1, 2026-12-28)

One press a save, `automation-d01-lane-13-0-1-logic` to `automation-d10-relative-13-0-1-logic` (`test_automation_mode.py`).
`logic automation` lists a curve that is off (`curve off`) and not the mode; `levels` reads the mode, the switch and the Volume curve's bit.

| Where | What | Values |
|---|---|---|
| `ivnE +63` u8, the track's environment object | the mode, and the button's power switch | 1 Read, 2 Touch, 3 Latch, 4 Write; bit 0x80 set while automation is off, the mode kept under it |
| `ivnE +45` bit 0x80 | Trim | |
| `ivnE +96` bit 0x04 | Relative | |
| a point's head `+15` bit 0x10 | the curve's own power button in the track header | set on every point of the curve that is off, on no other curve's |

13.0.1's mode menu has no Off: the switch is the button's own, and choosing a mode turns it on again. The curve measured
is a `± Volume`.

**A fader under a Volume lane.** Logic 13.0.1 opened a fader this tool wrote at -12 dB under a lane and, with the track in
Read, saved it at the lane's value (`levels-lane-read-ours-resave-13-0-1`); with the track's automation off it saved the
-12 dB (`levels-lane-off-ours-resave-13-0-1`). The lane's points are kept in both.
In Touch and in Latch it goes back to the lane as in Read (`levels-lane-touch-ours-resave-13-0-1`,
`levels-lane-latch-ours-resave-13-0-1`, `test_writes_kept.py`).
`levels` marks a channel whose lane sets its fader, `services/mixer/ride.py`: automation on, the mode not Write, the curve on. The
curve's bit is measured on a `± Volume`; that a `Volume` curve switched off leaves the fader alone is read from it.

**Turning a ride.** A Volume point's value is the u32 at head `+8`, a position in 8.24 as a fader's; `automation` shows its top byte. A
level is 40·log10(position / 90) dB, so `levels --ride` multiplies every point by 10^(dB/40): the ride moves by the same dB everywhere,
and an in-between point stays on the straight line it is on. The `± Volume` lane is left as it is, and so is the stored fader;
Logic's save set the fader from 60 to the lane's 50 (`levels-ride-ours-resave-13-0-1`).

**What Logic draws between two points** clicked in the tracks area (13.0.1, 2026-12-28, bar 1 to bar 3, `test_logics_ramps.py`): points
that carry bit 0x40 at head +15, evenly spaced, the last gap the shorter one. There are 32 to a position on a Volume or ± Volume lane
and one on a Pan or plug-in parameter lane (a position is 1/128 of the range), and none closer than 15 ticks on these two: 511 on
`automation-c23-volume-ramp-13-0-1-logic`, 36 on `automation-c25-parameter-ramp-13-0-1-logic`. The gap is cut to 1/65536 of a tick,
so where it does not divide the distance a last point falls just before the end. Each value is the line's at the whole tick, a u32 at
head +8 whose top byte is the whole number the Event List shows. On a switch, none: it holds and jumps
(`automation-c26-switch-13-0-1-logic`). A Volume fade to or from silence is denser in some saves, which is not copied. A Volume
lane of two bare points, at bars 1 and 3, held: the fader read 0.0, 0.0 and -7.1 dB at bars 1, 2 and 3 (13.0.1, 2026-12-28, read
in the inspector's channel strip, not saved). `services/regions/automation_ramp.py` writes these points for `automation --set`, and rebuilds both ramps byte for
byte from their two ends. Logic 13.0.1's save keeps every point of a written one (`automation-ramp-volume-ours-resave-13-0-1`,
`automation-ramp-pan-ours-resave-13-0-1`, `automation-ramp-parameter-ours-resave-13-0-1`).

**A parameter's number is a u16** at head +12: Pro-Q 4's Gain Scale is 555, 0x2B 0x02 (`automation-c22-gain-scale-13-0-1-logic`).
`logic automation` lists and clears it as 555, apart from a lane of parameter 43 beside it. `param_event` refuses to write a
number past 255.

### Track automation (`logic automation`, measured 2026-09-16)

Under the `Track Automation Root Folder` sequence (its `qSvE` at tick 34560 holds one 0x20 reference
per channel, the referenced table slot at data +0) sits one `*Automation` folder per channel: its
`qeSM` carries the name `*Automation` at `+18`, the track's object at `+234` and its own sequence id
at `+8`, the owner of the `qSvE` that holds the points. An event's head +2 is the sub-tick fraction
(u16, 0x8000 half a tick): Logic's region-border point sits at 38399 + 0x8000. A fader point is a
0x50 event — tick at head +4, fader id at head +12 (Volume 7, Pan 10), the fader byte at head +11
(unity 90); a plug-in parameter point is 0x51 to 0x5F — the type's low byte less 0x50 is the insert,
1 to 15 (Logic wrote 0x52 for a point it made on insert 2, 2026-09-23) — with the value at head
+8..+11 and the parameter index at +12: one of Logic's own numbers its parameters by float index
less one (the Compressor's Threshold is 0, its Knee 5), a third-party by AU parameter id; a number
past the plug-in's count names nothing in the Event List. The value is the u32 at +8 over 2^31 (its
top byte the Event List's val, 0..127). Logic lays it on the parameter's Controls slider: units =
floor(value × per), a rate per row — 128 for most, 201.5 for the Compressor's Mix and the Noise
Gate's Release (0..200 units), 483.75 for the Channel EQ's gains (0..480), 1058 for its frequencies
(0..1050), 161.25 for the Multipressor's compression thresholds (0..160) — clamped at the slider's
top (the Compressor's Threshold 100, Ratio 85, Knee 10, so Knee's automation reaches only 10/128 — a
lane carried onto such a short slider, four times shorter than its automation reaches, gets a note:
nearly a switch); the slider's own scale then gives the value, read at up to 44 positions into each
native map's `automation` table (Compressor, Noise Gate, Channel EQ and Multipressor, 2026-09-23;
Linear Phase EQ, Adaptive Limiter and the Limiter at every position, 2026-10-30, their `per` by the
rule the measured rates follow — 128 for a slider of up to 127 units, else the units × 128/127 to the
nearest quarter, Channel EQ's frequencies a quarter under it — consistent with `slider-lanes-ours` on the
seven rows its eight points cover, each shown at its bar on the predicted unit and value, the rule
holding every row of every map in the tests; a map may
carry the grid alone, with no vocabulary family: `settings` names it as having no settings vocabulary,
and `swap-plugin` and `tracking-chains` see no map there;
the rates from every row read in Logic at eleven automation values; a switch is on
from one unit; a written point aims at the middle of its unit so no rounding tips it down).
`automation --set "TRACK:slot N NAME=V@BAR,…"` writes such a lane from the parameter's own values:
one of Logic's own by its table name onto the slider unit nearest each value, a third-party by its
AU table's parameter name or id, or its map's vocabulary name, as the fraction of its range.
Logic-confirmed 2026-09-23 (`autoset-*`): the Event List named four lanes so written — a
Compressor's threshold on units 40, 52 and 76, its Auto Release 127 and 0, a Noise Gate's hold 25
and 20, a Pro-C 2's threshold 85 and 106 of 128 — and the Controls view showed a Multipressor's band
1 expander threshold, reduction and response on the written units, the points kept as written. The
same tables give the settings writers their grid: a native value is put on the nearer of the two
sampled slider positions around it before it is written (`slider.snap`; a value midway between two
positions of a linear row goes where the slider's own single-precision arithmetic puts it, value less
bottom over the step rounded half up, `linear_unit`, and so does a value between a linear row's
samples — every value Logic writes on such a row sits on a whole unit, and eight raw values between the
samples of Compressor, Noise Gate, Channel EQ and Multipressor rows came back on the predicted units,
2026-10-30, kept as Logic 13.0.1's save of it, `slider-linear-resave-logic-13-0-1`; on a knob-shaped row a midpoint down, or up where the row's
`tie` says so — six rows Logic laid up at all four midpoints measured on each, `slider-midpoints-resave-logic`
and `slider-ties1..3-resave-logic`, and the twenty-three sharing their curves at one each,
2026-10-31, kept as Logic 13.0.1's save of it, `slider-siblings-resave-logic-13-0-1`, where four other rows went either way; on Noise Gate Release and
the Multipressor's band 1 compression ratio the map's samples are display-rounded (53.7 for a stored 53.694,
1.977 for 1.97778), so a value midway between two of them is not the slider's midpoint — and a value in a gap between
its samples — Compressor Make Up, Noise Gate High Cutoff, the Multipressor's compression thresholds — the curve's value at the
nearest unit along them, unmeasured), so the re-save keeps it as written — most knob-shaped
rows are sampled at every unit for that (ratios, times, Q, the Channel EQ's frequencies at all 1051
positions), the linear dB rows every few. The Multipressor's expander threshold, reduction and
response rows carry no band name in the Controls view or the Event List (Logic's own parameter names
lack one); the view lists them band 4 first, and a lane on each band's row found them (`mbx` probe,
2026-09-23): the thresholds run 161.25 per 1.0 like the compression thresholds, the other two 128,
every band alike. Logic-confirmed 2026-09-23 (`snap-*`): raw floats between positions came back on
the positions the snap picks — a Compressor ratio 4.0 as 3.9, attack 20.5 as 20, release 115 as 110;
the Noise Gate's hold 205 as 210 — and a copy
written through the snap came back with every float as written. The Noise Gate's release positions
are not round numbers (351 came back 350.99: the display's tenth hides the rest), so there the snap
is exact to a hundredth. Logic-confirmed 2026-10-30 (kept as Logic 13.0.1's save of it, `slider-snap-raw-resave-logic-13-0-1`): ten raw values on
Linear Phase EQ, Adaptive Limiter and the Limiter came back on the snap's positions, five of them
midpoints the single-precision rule decides (a gain 1.55 as 1.5, a lookahead 51.5 as 52), and the
Controls view showed each position before the save. A third-party's value spans its AU parameter's range (`raw` in its map:
Pro-C 2's threshold -60..0 dB). Bit 14 of the type word (0x4051) is set on some of a real song's
parameter points and read as `flagged`; meaning unknown. Logic-confirmed 2026-09-23
(`auto-lanes-*`): four lanes written on a Pro-C 2 and carried into a Compressor by `replace-plugin
--translate` came back from Logic's Event List by name with the written units (40, 52, 76 on
Threshold), and the Compressor's Controls view followed them in Read (-30, -24, -12 dB); a band's
lanes the same way, a Pro-Q 4's onto the Channel EQ slots the plan placed its bands in and a
Pro-MB's onto the Multipressor's (`auto-eqlanes-*`, `auto-mblanes-*`: 1/0/1, -4/0/+6 dB, 1000/2000
Hz; -20/-12/-30 dB, 3.675/1.977, +1 dB). Head +15 is the Event List's selection state on a point it
just made (1, 0x81 on the anchor), rewritten on save. Every folder keeps its points in (tick,
fraction, type, fader, relative) order. Logic's Automation Event List (read for every automation
golden, 2026-09-17) shows a fader point at the tick and value the reader reads, the half-tick point
as the display tick before it, a relative point as `± Volume`, and a plug-in parameter point by its
index with a 0-127 Val (63 for High Shelf Gain's float 1.0; that mapping is unmeasured). `Create 1/2
Automation Point(s) for Visible Parameter` writes at the selected regions' borders (on a track
without a region it writes nothing). Convert Visible Track Automation to Region Automation adds an
unreferenced sequence naming the track at `+234` with the region's copy of the points. The arrange
row's byte at +84 is the lane the header shows (a fader id). A Pan lane chosen in the header popup
wrote no point through the region-border command; unmeasured.

### Session Player regions (`logic sessionplayer`, measured 2026-09-13)

The settings are JSON in a `MneG` record: `+0` u32 the payload size, `+28` u32 the JSON's
length, the document at `+36`. Its top-level scalars are the editor: `rComp` Complexity,
`fillsAmount` Fill Amount, `swing` Swing (one move per save), `fillsComp`, `humanize`,
`dynamics`, `ghostNotes`, `pushPull`, the enable flags, `CharacterIdentifier` the drummer,
`Preset.Name` the preset, `PresetDirty` once anything moved. `GeneratorMemento` is the
generator's bookkeeping; the performance is the notes in the region's own sequence, whose
`qeSM` names it "Drummer - …". Records pair with drummer sequences in file order: one region on
those saves, and twenty on `drummer-20-acoustic-13-0-logic` (Logic 13.0), where eighteen records'
`CharacterIdentifier` is `Acoustic ` and the region's name, one more is that with a space after it
(`Acoustic Drummer - Modern Motown `), and the twentieth, `Acoustic Drummer - Britpop`, sits with
the region Logic names Psychedelic Rock.

### Plug-in identity (`logic plugins`)

A `UCuA` payload's u16 at `+4` is its kind: **1** an instrument or audio effect slot, **2** a
MIDI effect's, 0 a send, 3, 4, 5 and 7 the channel's property records. A slot names its plug-in
in its header, in every record class on hand and with or without a state behind it
(`slot_identity.slot_header`; every slot of the public corpus, 2026-10-05):

| payload | |
|---|---|
| `+120` | 12 bytes, Logic's short name for the plug-in, NUL-padded: `Klopfgeist`, `Q-Sampler`, `AUAudioFile` |
| `+132` | the maker, four letters stored reversed: `GAME` and `MELC` are Logic's own, else an Audio Unit's manufacturer |
| `+136` | Logic's own: a variant word — 0, but 33 on Echo (type 147 beside Tape Delay), 366 on Sample Alchemy (type 313 beside Alchemy), 1 on the Test Oscillator loaded as an instrument, and on a Studio instrument which one it is. An Audio Unit: the component type reversed (`xfua`), `xara` on an ARA plug-in whose embedded preset says `aufx` |
| `+140` | `GAME`: the type id, the word after `GAMETSPP`. `MELC`: a four-letter code reversed. An Audio Unit: the subtype reversed |
| `+150` | 0xFF on a slot whose plug-in window was opened before the save, 0 on the slots of that save not opened (Logic 13.0.1: the three of fourteen opened, `translate-nectar-long-chains-ours-resave-13-0-1-logic`) |
| `+151` | bit 0x08: the slot is the channel's instrument — set on every instrument and generator, Logic's or an Audio Unit's (`aumu`, `augn`), and clear on every effect, whatever its key. 0x02 on every MIDI effect. 0x10: the plug-in's window has been open |

The header's type id is the `GAMETSPP` block's on every slot of Logic's own that has that block,
and its three words are the embedded preset's component on every Audio Unit slot. A slot can
carry a header and no state: a Remix FX never opened is 192 bytes. A third-party slot also
embeds an AU preset plist whose `type`, `subtype` and `manufacturer` integers are the
component's four-character codes (`au.services.embed`), which is where `plugins` reads the
component. The string at `+14` is a preset name, not the plug-in's.

**The instrument slot of a new software instrument track** holds Apple's `AUAudioFilePlayer`
(`appl`/`augn`/`afpl`, the 656-byte record; `instrument-control-logic`).

**Logic's own instruments** (Logic 12.4, each chosen in the slot's own menu on
`tracks-instrument-logic`'s Inst 1, one save each, `instrument-<name>-logic`, 2026-10-05). The
state after the header is one of four kinds: a `GAMETSPP` float block like an effect's; a
`MELCPMAS` or `MELCTSPP` block on the plug-ins named by a code; or, after the marker `46ia`,
text — Alchemy's preset text, as an Audio Unit's slot holds its XML plist there.

| instrument | short name | header | state |
|---|---|---|---|
| ES1, ES M, ES P, ES E | as named | `GAME` 189, 201, 202, 203 | `GAMETSPP` |
| Vintage Electric Piano, ES2, Vintage B3 | `E-Piano`, `ES2`, `Vintage B3` | `GAME` 213, 214, 216 | `GAMETSPP` |
| EFM1, EVOC 20 PolySynth, Sculpture, Vintage Clav | `EFM1`, `EVOC PS`, `Sculpture`, `Clav` | `GAME` 219, 220, 222, 223 | `GAMETSPP` |
| Ultrabeat, Retro Synth, Drum Synth | as named | `GAME` 238, 279, 281 | `GAMETSPP` |
| Klopfgeist; Test Oscillator | `Klopfgeist`, `TestOsc` | `GAME` 158; 253 with word 1 | `GAMETSPP` |
| Alchemy; Sample Alchemy | `Alchemy`, `S-Alchemy` | `GAME` 313; 313 with word 366 (variant bases 2464, 2465) | `46ia`, text |
| Drum Kit Designer, Sampler, Quick Sampler | `Drum Kit`, `Sampler`, `Q-Sampler` | `MELC` `ANML`, `SAM1`, `PRRT` | `MELCPMAS` |
| Vintage Mellotron, Studio Horns, Strings, Piano, Bass | `Mellotron`, `Horns`, `Strings`, `Piano`, `Studio Bass` | `MELC` `InWr` with word 1, 2, 3, 4, 5 | `MELCTSPP`, holding a `GAMETSPP` block typed 312 of 5020 floats (the five share it) |
| External Instrument | `External` | `MELC` `ExI2` | `MELCTSPP` |

ES M, Klopfgeist and Vintage Mellotron load mono; the rest stereo. Studio Horns and Vintage
Mellotron were saved with their sound packs not installed (Logic's offer declined).

**Loading an instrument from the slot menu changes three things** (each save against
`instrument-control-logic`): the slot record; the channel record; and the channel's two Smart
Controls archives, the first appearing with the instrument's mappings. In the channel record
`+86` says the chain's input is stereo — on an instrument channel, its instrument — and bit
0x04 of `+78` with `+123` are the channel's width, its chain's output: an instrument channel
reads 243/0/1 with a mono instrument and 247/1/2 with a stereo one, and under a stereo ES2 that
a mono ChromaGlow follows Logic left 243/1/1 and the effect mono
(`instrument-es2-over-chromaglow-logic-13-0-1`). The same holds off instrument channels: a stereo
audio channel reads `+86` 1, and 0 where a Mono → Stereo plug-in widened a mono input.

`add-plugin` and `replace-plugin --at 1` write the slot and the channel record from a library
donor: the instrument keeps the width it was saved at, `+86` follows it, and the channel's
width follows too when no effect comes after (`transplant` gives the destination the source
channel's three bytes). That reproduces Logic's slot and the channel record's width bytes
(`+78`, `+86`, `+123`) on all 27, and over the ChromaGlow; Logic's own load also sets the
channel record's `+160` (and `+109` on Studio Horns and Studio Strings), which ours leaves. They leave the archives as the track had them. Logic 12.4
opened seven such copies with no alert, the instrument in its slot, and re-saved them
(`instrument-write-*-mine` and `-logic`): ES2, ES M, Drum Kit Designer and a transplanted Retro
Synth came back record for record; Studio Piano and Alchemy came back with the two archives
Logic's own load writes, made by Logic on open; Alchemy's preset text came back with its
`DataLoc` and `Attribs` lines rewritten for the new project; and the Sampler's slot came back 16
bytes shorter, exactly as Logic's re-save of its own Sampler save does
(`instrument-sampler-resave-logic`). So ES2, ES M, Drum Kit Designer, Retro Synth and Sampler
open with the track's Smart Controls unmapped where Logic's own load maps them.

**MIDI effects** (`instrument-fx-<name>-logic`, one in Inst 1's first MIDI FX slot each): a
record of kind 2 with the same header and a `GAMETSPP` block — Transposer 290, Arpeggiator 300,
Scripter 302, Note Repeater 303, Randomizer 304, Modifier 305, Velocity Processor 307, Chord
Trigger 308, Modulator 309 — its three channel counts 0, and the channel record's flag word for
its key set. MIDI effects are keyed after the shown slots with an index of their own: the first
at slot base + shown slots with index 0 (key 4 on the blank project, the key under the
reference's place, also with a ChromaGlow at key 3: `instrument-fx-midi-and-audio-logic-13-0-1`), a
second at the next key with index 1, which moved the reference's place and the channel's archive
up a key (`instrument-fx-two-midi-logic-13-0-1`). So the place is slot base + shown slots + 1, plus one
for each MIDI effect past the first on the channel that has the most (`slots._base_from_words`).
`plugins` lists a MIDI effect as one; it is no insert to `project` and no slot to the validator,
and `add-plugin` refuses one as an audio effect. Writing a MIDI effect, and adding audio slots
on a project that has some, are not measured.

The same saves name four audio effects: ChromaGlow (`GAME` 321), EVOC 20 TrackOscillator
(`GAME` 188, short name `EVOC TO`), Auto Sampler (`MELC` `_AS_`, `MELCTSPP`) and I/O (`MELC`
`_IO_`).

**Drum Machine Designer is not a plug-in record** (measured in Logic 12.4, 2026-10-06, and kept as
Logic 13.0.1's save of it, `instrument-drum-machine-designer-logic-13-0-1`). Chosen in Inst 1's
instrument menu it builds its Empty Kit track stack and writes no slot that names it: the stack's
main is an aux (Aux 1 here, made stereo) carrying a 192-byte property record of kind 5 at key 7 with
the kit's name at `+16` and its category (`Electronic Drums`) at `+80`; the kit's send effects go on
the next two auxes (ChromaVerb on Aux 2, Stereo Delay on Aux 3, both stereo); and Inst 1 is left
with no instrument slot at all, two sends (keys 0 and 1) and a kind-5 record of its own. The slot
base grew from 2 to 3 (Inst 2's Klopfgeist moved from key 2 to 3), seven `karT` records and three
Environment objects were added. `plugins` and `project` read such a project and list the two send
effects; nothing reads the kit.

**Pedalboard's stompboxes** (`instrument-fx-stomp-<pedal>-logic`, one pedal each in Inst 1's
first Audio FX slot from the menu's Amps and Pedals > Stompboxes > Delay | Distortion |
Dynamics | Filter | Modulation | Pitch rows, Logic 12.4, 2026-10-06). All 35 are `GAME` 273,
Pedalboard's type, with a `GAMETSPP` block of that type 232–260 bytes long against the whole
Pedalboard's 2001 floats; each has a header word of its own (1–37, 10 and 11 unused, 0 the
Pedalboard) and a variant base of its own, 1640 Vintage Drive to 2196 Grit in header-word
order, 16 or 17 apart (`PLUGIN_VARIANTS[273]`). The short name is the pedal's, cut to twelve
bytes (`FaceFuzz`, `Rawk!`, `Fuzz`), so the base is what names it: `plugins`, `project` and
`donors` give the pedal's menu name, and a donor files as `273v<base>`.

### Hidden

`karT +0` bit `0x04000000`. The values seen are `0x24000001`, `0x241c0001`, `0x24080001`
and `0x4000001`; testing for one value misses the rest (the template's Rack 1 is hidden).

### Groups (`logic group`) — measured, 2026-09-05

Twenty-eight single-change saves in Logic 12.3.1 (a group made on one track, a second
member, a second group, a rename, then every box in Group Settings toggled once) pin the
whole structure. A group is a **sequence triple of its own** — `qeSM` / zero-size `karT` /
`qSvE`, header `+6` = `0x11` — placed after the last `rpyH` record and before the first
`ivnE`, one per group in slot order (`+10` = 0, 4, 8 …; group N sits in slot 4(N-1)).

| where | meaning |
|---|---|
| `qeSM +8` | the triple id, repeated as the `qSvE`'s owner; any unused id (Logic gave 82, then 43) |
| `qeSM +16` | u16 name length; the name follows, padded to an even length |
| `qeSM +70` + padded name | u32 **settings**, one bit per box: 0 Volume, 1 Pan, 2 Mute, 3 Solo, 8-15 Send 1-8, 16 Editing (Selection), 17 Track Zoom, 18 Color, 20 Record, 21 Hide, 22 Quantize-Locked (Audio) **inverted** (set while the box is off), 23 Track Alternatives, 24 Automation Mode, 26 Input. A fresh group is `0x81400005`; bit 31 is the table's **On** box (clear on a switched-off group; two groups switched off, 2026-09-13) |
| `qSvE` | one 32-byte **event per member per linked fader** — Solo, Pan, Mute, Volume (`EVENT_ORDER`): the one order every Logic save on hand fits, Solo before Pan on `group-hide-logic` and `group-solo-logic`, Pan before Mute before Volume on 13.0's re-save of a write (2026-11-13), Solo never seen beside Mute or Volume; every other box is flag-only — then a 16-byte tail. `+4` = the member's object id × 2; `+12` the fader as Logic numbers them (7 Volume, 9 Mute, 3 Solo, 10 Pan); `+8` u32 the member's value for it as its channel stores it (the fader's fixed-point word, `0x5a000000` at unity; the pan byte in the top byte, 64 = centre; 0 for Mute and Solo), its halves repeated at `+20` and `+30`. |
| `ivnE +24` | the member's **groups as a bitmask**, bit N−1 = group N (measured on a Create Group that put overhead tracks already in group 1 into group 4: they read 9) |
| `gnoS` | a `<0x11><slot>` entry per group in both runs, directly before the object entries |

Nothing else moves: the row's `+4` and the channel's `+92`, both candidates before the saves, stay
put. `services/arrange/groups.py` reads all of it and `groups_write.py` writes it; the writer reproduces six of the saves byte
for byte in the triple, the numbers and the registry pair. Create Group sets the new bit and leaves
a member's other groups and their events alone; leaving a group is composed (events out, bit
cleared), not measured. `apply-template` carries the template's groups by name — made in the session
when missing, paired rows put in them, a row grouped where its template row is not taken out — as
its last step, so the events carry the fader the template set. Confirmed: the migrated song opened
in Logic with `1: OH` / `2: Room` in the mixer's Group row, and Logic's re-save kept both group
records byte for byte and the row list unchanged.

The events are not always all there, and that is Logic's doing. A switched-off group carries
none (`songb-bars-9-12-logic`). Logic 12.4, re-saving sessions it had only opened, kept every
group's settings, members and Mute events and dropped every Volume event
(`tracking-template-12-4`, `mix-01-12-4`, 2026-10-04), while two other 12.4 saves of a session
kept them (`tracking-convert-after-logic`, `tracking-convert-resave-logic`); and Logic 12.3.1
wrote missing Volume events back when it saved a copy that lacked them (`width-tracking-logic`).
What decides it is not known. So a missing event is no fault: `group_errors` reports an event
for a track or fader the group does not link, or a repeated one, and nothing else about them.
`missing_group_events` counts the missing ones apart, and `integrity.regressions` refuses a write
that leaves more missing than its input had.
On Logic's blank-born project the sequence create, assign, add, assign keeps one event per
member per fader (`tests/goldens/test_groups.py`, 2026-09-13).

Leaving a group was composed until 2026-09-12: Logic's own No Group on one member of a group
made by `logic group` on a blank project (Logic re-saved that group intact first) changed the
group record, the object's group bit and nothing else the leave owns — `assign(…, 0)`
reproduces it; the bytes that differ are the selection made by clicking the track.

### Flex and audio quantize (one tracking project, eleven single-change saves, 2026-09-13)

The owner's live-drum quantize procedure, saved after every step, then re-saved after a flex
mode change and after each of four Quantize values. Everything below is from those saves; the
project is private, so the facts are pinned here and in synthetic tests.

- **Region entries live in the song container's `qSvE`** (the sequence named after the project,
  head `70 03 01 00`), 80 bytes each; `+44` is four times a **counter that keeps counting past
  deleted regions**, so neither the counter nor its distance from the smallest is a record
  index; `regions.py` ranks the counters of every sequence.
- **Enabling flex on a region** (Quantize-Locked (Audio) does it for every group member) sets
  the entry's `+15` bit 4 (bit 7 there is *selected*) and appends two 80-byte **marker blocks**:
  byte 7 = `0xAA` on every block; `+6` = `07` start anchor, `03` end anchor, `01` transient;
  `+0` i32 **source** in samples, `+12` i32 **target** in ticks (960 per quarter, 3840 per 4/4
  bar; the region start is 0), `+8..11` the target's fraction, `0x88` at `+23`, `+39`, `+55`,
  `+71`. The start anchor sits one beat before the region (`-13230` samples at 200 BPM, 44.1
  kHz; target `-960`); the end anchor sits 1024 samples past the region's last frame while it
  is only flexed and **at the last frame once quantized** (target = frames in ticks, with the
  fraction). A written anchor left at +1024 comes back as kind `04` with Logic's own `03`
  before it; two hits snapping to one grid target come back as the one nearest it; with
  Quantize Off the hits are kind `05` with their unmoved, fractional targets.
  `regions.entry_offsets` steps over the blocks. A region bounced in place on a flexed track carries
  the two anchors as an **identity map** — source 0 to target 0, its last frame to its length in
  ticks with the fraction, `+15` bit 4 clear, `+32` `ffffffff`, `+48` bit 7 set — on every drum
  region of a live set (2026-10-25). **Blocks past the anchors are the file's markers, relative
  to the region's start**: a region at an offset carries each of the file's markers at source
  equal to the marker's file position minus that offset, and target the same in ticks (the
  owner's saves, 2026-10-25), so a
  region sees markers before its start and past its end; kind `06` blocks (one per bounced drum
  file on another set, past the end anchor) and kind `00` transients are such markers. A split or
  trim of a region whose list is the two identity anchors and then only kinds `00`/`06` writes
  each piece the two anchors for its own length and the markers shifted by its new offset
  (`region_entry.identity_anchors`, `_shifted_block`); any other list — a quantized region's hits
  — is refused.
- **Quantize** on a flexed region: `+13` = 1, `+48` bit 7, `+32` = the slot of a new sequence
  triple per region named **RBA Sequence** (309-byte `qeSM`, empty `qSvE`, a registry pair):
  `+8` its id, `+88` the region length in ticks with fraction, **`+102` i16 the Quantize value**
  — 0 Off, `-2·(7 − log2 d)` for 1/d (1/4 = -10, 1/8 = -8, 1/16 = -6, 1/32 = -4). Logic then
  writes one transient marker per detected hit with the target on the grid; on the first
  quantize only the first Q-Reference region carried them (the markers for every region), a later
  value change wrote the full list on every member. **Logic does not rebuild the markers on
  load**: a save with the markers stripped and the parameter kept came back with two anchors
  per region. The markers are the quantize; a writer has to make them.
- **Across every Logic-written `ProjectData` under `resources/` (2026-09-14)** neither bit marks
  a region reliably: Logic writes marker blocks on entries without `+15` bit 4 and sets the bit
  on entries with none, and `+48` bit 7 is on many entries that name no sequence. What holds on
  every one: a chunk carries `0xAA` at byte 7 exactly when it carries `0x88` at `+23/+39/+55/+71`,
  no block precedes the first entry, and blocks need not start `07` or end `03`. Every entry
  whose `+32` is not `0xFFFFFFFF` names a sequence triple whose `<0x17><slot>` pair is in both
  `gnoS` stride runs; an audio entry with no sequence carries `0xFFFFFFFF`. Hit targets rise
  strictly within every marker list. Nearly every entry naming an RBA Sequence has `+48` bit 7
  clear; many saves carry RBA Sequences no entry names; many audio entries name a 309-byte empty
  sequence called **MIDI Region**, not RBA Sequence.
- **Per channel object** (`ivnE`): `+80` = 1 while the track is selected (many at once);
  `+154` bit 4 = **Q-Reference off** (`0x80` → `0x90`);
  three bytes at the padded name's end + 402 − 18 hold the **flex mode**: `02 03 02` Slicing,
  `05 00 05` Monophonic (the Q-locked group takes one member's mode for all), and on 13.0.1 `04 03 04` Rhythmic, `06 01 06`
  Polyphonic, `09 00 09` Speed, `08 02 08` Tempophone, `0a 03 0a` Flex Pitch; Percussive is `+154` bit 5 (0x20), clear when ticked
  (`flex-c19-percussive-13-0-1-logic`, `flex-c20-percussive-off-13-0-1-logic`) and left alone when another mode is chosen
  (`flex-c29-slicing-after-monophonic-13-0-1-logic`; the modes, `flex-c13-slicing-13-0-1-logic` to `flex-c21-pitch-13-0-1-logic`,
  `test_flex_modes.py`).
- **Writing it** (`services/regions/quantize_drums.py`, `logic quantize-drums`): `onsets.py` finds the hits
  in the reference mics (peak envelope, a 24 dB rise over the quietest 30 ms before — for a file's
  first hop, the track's quietest hop — at most 21 dB under the track's peak). Tuned against the
  union of the transients Logic marked on the take at 1/16, 1/8, 1/4 and 1/32 (310; the later lists'
  sources are mostly the raw positions, a minority re-detected a few ms early on the rendered
  audio): 78% of them found within 10 ms, 88% of ours among them, 0.5 ms median position error on
  the exact subset, `flexmarkers.py` writes the blocks and the RBA triple, `flexmode.py` the
  object's Q-Reference and mode bytes; the region's first frame in its file (`gRuA +6`) is taken off
  every hit.
- **The audio file** grows too: Logic appends `LGBM` (a beat-marker cache, 8.6 KB for 212
  markers, pointer-like words, unread here) once flex is on, and `EAPD`/`EAFP` (pitch analysis,
  ~500 KB) for Monophonic; every recorded file already carries `ResU` (zlib JSON, the Smart
  Tempo recording context) and `LGWV`. RIFF chunks after `data` are byte-padded; `data` is not.

### What a track add writes (two clean saves, 2026-09-01, Logic 12.3.1)

**A mono audio track** (`02-baseline -> 03-add-audio-track`, +40 bytes of gnoS, everything
else accounted for):

- `NumberOfTracks` +1; one `ivnE` object cloned in shape from any track object — new id,
  name, fresh tail UUID, colour byte, `+148` icon word; one arrange `karT` row (58 B, `+14 = 0`,
  fresh row UUID, `+51 = 0x07` for an audio track / `0x85` for an instrument track), inserted at
  the position with every later key renumbered; one row in the flat all-tracks list; and one
  **sequence triple** — `qeSM` (345 B, contains the lane name `*Automation`), a zero-size
  `karT` marker, `qSvE` (16 B) — inserted in slot order (below). That `qSvE` is the closing
  event alone, `f1000000ffffff3f0000000000000000`, even beside tracks that carry lanes (Logic
  12.4, `addtrack-lanes-after-logic`); every automation folder on hand ends in it. The writers
  clone the pattern's triple and keep only that event.
- **Binding**: a pre-allocated `Audio N` stub (253 B, already labelled) flips `+24/+25` to
  `01 01`, gets the width triple (mono 211/0/1), its own UUID = the new object's tail UUID,
  and its input UUID = `Input 1`'s. Its destination UUID already pointed at Stereo Out.
- **`gnoS`**: two object entries in the id-ordered registries — 24-byte `<u32 0x14><u32 id>
  <UUID>` and 16-byte `<0x14><id><v1 time fields>` — right after the highest id's; the pair
  keyed by the new index-table slot word (`<0x17><slot>`, same two shapes) filled with a fresh
  UUID and its time; the 16-byte `<0x17><4>` and `<0x17><8>` stamps (the arrange and flat
  lists) refreshed; and the selection fields (`+94`, `+210`, `+214`, and the opening copy `+910`, `+914`). Everything else in gnoS
  that moves also moves on a no-op save — per-save nonces.
- The index table — the `qSvE` with one entry per track object (not the largest: a mixed project
  holds a far larger region table repeating track ids) — 80-byte entries, then a 16-byte tail —
  gains one entry **before the tail**: the object id at `+16`, the sequence index at `+20`, and at
  `+32` the lowest slot word (multiples of 4 from 20) no other entry uses. Every entry whose
  sequence index is at or past the new one moves up by one.

The real-file goldens run on a re-saved Mix template staged by `tests/_paths.py`, and check the
invariants above rather than bytes.

`logic add-track` reproduces all of that (`services/arrange/addtrack.py`): against Logic's own add it yields
the same record set at the same positions, the index table and count record byte for byte, and the
registry entries at the same offsets; what differs is minted values (UUIDs, the `qeSM +8` ids Logic
renumbers) and per-save nonces. **Confirmed in Logic 12.3.1 on 2026-09-01:** the project opened, the
new track was there, the source track was intact, nothing else changed.

**A software instrument track** allocates a channel differently: Logic **inserts a new `OCuA`
record** right after the pattern track's channel (265 B payload, Logic's default instrument-slot
record and one property record — kept in `inst-track-12.3.1.json` under the data root, instance
UUIDs re-minted), **renumbers the owner field of every record after it**, relabels the following
`Inst N` channels (`+6`, `+66` and the label all move up one) bumps the channel index of every
object bound above it and the stamp of every object above the pattern's, and adds one to the
channel-count record `nCuA`: a 132-byte head over one u32 per channel record, `+26` the total, then
a u16 per strip class — `+28` Audio, `+32` Aux, `+34` Inst (the one a save moved), `+38` Bus, `+40`
Master and Sub together (these counted from the file, not measured by a save). Audio tracks never do
this because `Audio 1-35` stubs pre-exist. `logic add-track --instrument` does all of it; the index
table and count record it writes are byte-identical to Logic's. **Confirmed in Logic 12.3.1 on
2026-09-01** (both tracks present, the click still plays).

**Where a fresh channel record goes, and its keys.** Every Logic save keeps the mixer records in
owner order (every golden). A fresh channel takes an owner, every channel from it moves up
one, and its record goes after the highest owner below it; placed after the channel records'
trailing 14-byte shells instead, Logic's re-save dropped every plug-in in the project
(`addtrack-order-*`, 2026-09-23). The default instrument records in `inst-track-12.3.1.json` were
measured at slot base 4, property base 12 (keys 4 and 15): the instrument sits at slot index 0,
the keyed archive at the property base + 3, so in another project they take that project's keys.
Left at 4 and 15 in a base-2 project, Logic refused to open a migration ("The operation could not
be completed.") — and opened the same file once only those two records' fresh ids were changed
(`legacy-migrate-keyed-mine`, `-idswap-mine`, 2026-09-24). `validate_project` refuses both
shapes: a plug-in whose +6 index disagrees with its key, a keyed archive off its key.

**The default instrument slot's id and its closing word.** The 656-byte instrument-slot record
keeps its instance id at `[len-20 : len-4]`, followed by a u32 that is 0 in every such record of
the public corpus (131 of 131) and that Logic 12.4 writes back as 0; the keyed archive's id is
its last 16 bytes. An id minted over the slot's last 16 bytes leaves random bytes in that word,
and with a large value there Logic 12.4 refuses the project ("The operation could not be
completed."): three values near 2^24 were refused, and the same file opened with 0, 1 and a
negative value (2026-10-01). The 2026-09-24 refusal above cleared the same way — by re-minting
those ids — so it may have been this word and not the keys.

**A stereo instrument channel takes its width from the instrument slot.** Written with the
channel bytes alone (`+78 +81 +86 +123` = 247 8 1 2) over the default mono slot, Logic 12.4
saved the channel back as mono (243 8 0 1). `+84` and `+119` are 2 on Logic's own stereo
instrument slot (`sessionplayer-track-logic`, another plug-in's); with those two set, Logic
12.4 kept the channel stereo and itself wrote `+81` 2 and `+116` 255 (mono 1 and 254). Both saves
were remade and kept 2026-10-30 (`addtrack-inst-stereo-chan-mine`/`-logic`: the channel back to
243 8 0 1, the slot untouched; `addtrack-inst-stereo-outs-mine`/`-logic`: the channel kept, the slot
made 2 2 255 2). With all four written, Logic 12.4 kept the slot record
byte for byte (`addtrack-inst-stereo-mine`, `-logic`, 2026-10-01).

**The sequence triple and the index table are linked by slot.** The three records of a
triple share a header slot (`+10`); the table entry with that slot word at `+32` names the
object (`+16`) and its index (`+20`), and the `qeSM` repeats both: `+234`
the object id, `+242` the index negated, plus `+300 = 382` on a fresh track and a kind byte at
`+39` (9 track, 20 stack). A new track takes the lowest free slot word and goes into the stream
in slot order; no other triple moves. `qeSM +8` (repeated
as the `qSvE` owner) is a per-triple id Logic renumbers on its own saves — any unused value
serves. Measured on both adds; `services/stream/sequence.py`.

**The index is the object's place in the mixer-order track list**, counted from 1: on every
public Logic save (2026-10-03). Logic re-lays an entry that is off its place on the next open, and where the object has no arrange
row it gives the sequence to whichever object holds that place (an aux in use with no track
came back as `Preview`'s). `table_index.sync_indices` sets every entry, and its own triple's `+242`,
after a writer adds a channel or a row; with that Logic re-saved a written route, send, stack
and convert with the table as written (`route-bus-*`, `send-bus-*`, `stack-summing-*-resave-logic`,
`stack-convert-*-resave-logic`), and `integrity.regressions` counts the entries off their place.

**Three more things a row add must keep straight** — get any of them wrong and Logic's
re-save drops or misplaces rows (measured 2026-09-04; `services/regions/regions.py`,
`services/stream/registry.py`):

- **The song container's row count.** The `qeSM` of the triple that holds the arrange rows
  carries `rows x 60` as a u32 269 bytes before its end (its name is variable-length, so the
  field is addressed from the end; every file on hand). Logic reads that many rows and silently
  drops the rest on its next save — a migration came back as its first 11 rows plus Master.
- **Region placement.** The same container's `qSvE` is an event list of 80-byte entries and
  a 16-byte tail; an entry placing a region carries the track's object id at `+16`, the
  track's 1-based arrange row at `+20` (the object's first row when a channel has two) and the
  region's slot at `+32`. Logic renumbers `+20` when a row moves (`37 -> 38`); every entry
  on hand agrees. Left stale, a region shows on whatever track now sits at that row.
- **Registry slot entries.** gnoS's two `0x17` runs hold one entry per multiple of 4 from 0
  to the highest sequence slot in use; a slot past their end gets appended, with every
  skipped word, the way Logic's re-save extends them.

**The track name is the user's only when `ivnE +45` bit 0 is set**: clear, the arrange shows
the channel-strip setting's name instead (`Rack 2` read `Rack`, the vocal tracks read `Vox -
Lead`). Every named track on hand sets it; Logic's own fresh adds, auto-named `Audio N`,
do not. `rename_track` sets it; `add-track` sets it unless the name is the strip's own label.

**Selection** lives in four places Logic moves together — the row (`+40` bit `0x20`, `+43`
= `0x40`, `+0` bit `0x10000` on an instrument row), the object (`ivnE +80`), and gnoS (`+94`
object id, `+210`/`+214` the 1-based row, `+910`/`+914` the same row) — and the previous holder is cleared. Every writer
that adds or moves a row ends by selecting it (`services/arrange/selection.py`).

**Reorder** (`06 -> 07`, Ride dragged above Hi Hat): the two rows swap keys; no table moves.
`logic reorder` reproduces it — the only remaining difference from Logic's file is selection
state. **Save Channel Strip Setting** copies the channel's records out (see `stripsave.py`)
and rewrites the channel's `.cst` reference label to the new strip name.

**Colour** is `ivnE +155`, a palette index (`08-colour-kick`: Kick In 96 -> 64, nothing else
moved); `logic colour` writes it. `+45` is a state flag a fresh object clears.

**A stale index-table entry is not a pattern.** Logic's own files keep a few entries whose
triple carries object 0 and reads as a group's (`link_errors` lists them).
A track cloned from one comes back as a group with no registry entry and the
write gate refuses the copy. The add path takes a pattern only when its entry leads to a track
triple carrying the object itself (`addtrack._sound_entry`, 2026-09-08).

### Summing stacks (Logic's own, 2026-09-12; written 2026-10-02)

Logic's Create Track Stack of each kind over three audio tracks on a blank project: a folder
stack's header row is a grouping object bound to a `Sub N` strip; a summing stack's header is
a grouping object bound to an `Aux N` strip (named `Sum N`, stereo), and every member's output
is re-routed to that aux's bus. The grouping flag alone is not the tell — plain aux, instrument
and output tracks carry it too — so the reader takes an Aux-bound grouping row as a summing
header only when the row under it sits one level deeper (an aux inside a folder stack is
followed by its sibling, at its own depth). A track dragged into a summing stack (Logic 12.4,
`stack-summing-dragged-in-logic`) takes the bus as its output, by UUID and by word, with its row
one level in; its parent pointer and stack index stay as they were, and dragged back out
(`stack-summing-dragged-out-logic`) it keeps the bus. `move_to_stack` writes the same — Logic
re-saved one with every row, route and stack kept (`stack-summing-move-resave-logic`). Only a
direct member takes the bus. A track dragged into a folder inside a summing stack keeps its
output and takes the folder's stack index (`stack-drag-into-folder-after-logic`); a folder
stack dragged into a summing stack moves its rows and nothing else, its tracks still on their
outputs (`stack-folder-into-summing-after-logic`); a summing stack dragged in has its aux
output to the outer bus while its members stay on its own
(`stack-summing-into-summing-after-logic`). `stack_place` writes each, and a track added
beside a summing stack's members is routed the same way; a row moving within its summing stack
keeps its output, as Logic's own saves keep some subtracks routed elsewhere. Logic's manual has
any track added to a summing stack take its bus, and a track dragged out go to Stereo Out; the
drags above and Logic 12.4's own drag out, which kept the bus, are the file, and the file wins.
A track dragged out of an inner stack to a direct place in the summing stack around it takes
that stack's bus, out of a folder (`stack-out-of-folder-after-logic`: output word, destination
UUID, stack index cleared) and out of a summing stack (`stack-out-of-inner-summing-after-logic`)
alike; Flatten Stack on a folder inside a summing stack changes no channel record, so a track
on another output stays there (`stack-flatten-in-summing-after-logic`). A summing stack dragged
out to the top level keeps its aux on the outer bus (`stack-loop-out-logic`), and the outer
stack dragged into it then has its own aux sent to the inner bus: the two auxes feed each
other, saved with no alert (`stack-loop-after-logic`). `routing_loops` names such a loop.
Create Track Stack over a stack's header makes a stack around it. A folder around a summing
stack (`stack-folder-around-summing-after-logic`) and around a folder
(`nest-stack-in-stack-logic`) changes no routing: the rows go one level in and the inner
header's strip takes the new folder's index. A summing stack around a folder
(`stack-summing-around-folder-after-logic`) routes the folder's tracks to the new bus and makes
the new header the parent of the folder and of each of those tracks, their stack index still the
folder's. The folder has no output of its own, so that stack outputs to Output 1-2 and takes
no bus's aux as its main track, whatever its tracks fed: over a folder whose three tracks were
all Bus 1 had, Logic made a new aux on Bus 2, moved the tracks onto it and left Bus 1's aux as
it was, a track or not (`stack-summing-busfolder-after-logic`, `-track-after-logic`,
`tracking-sum-busfolder-after-logic`). The new header takes its first member's colour, the
folder's there. A summing stack around a summing stack
(`stack-summing-around-summing-after-logic`) routes the inner aux to the new bus and parents
its header to the new one; the inner members stay on their bus. Logic 12.4 re-saved a written
copy of each move and each wrap with every row, route, parent, table entry and channel record
as written (`stack-*-ours`, `stack-*-resave-logic`, 2026-10-04). A new folder stack's strip is
the lowest `Sub` out of use, as a convert leaves one: Logic sets `+24`/`+25` and the strip's
own UUID to the new header's and changes nothing else of it, adds no channel record, and keeps
the `Sub` rows of the mixer-order list in strip order (`stack-sub-gap-after-logic`,
`stack-sub-after-convert-after-logic`). A strip the convert left with the folder's level or mute
is put back at its defaults: `+85` to 90, the fixed word at `+116` to `00 00 00 5a`, bit 0 of
`+90` cleared (`stack-sub-level-after-logic`, `stack-sub-muted-after-logic`); its pan is kept and its
inserts and sends removed (`stack-sub-settings-reused-after-logic`, 2026-11-04). In those two saves
the new header also took the object id of the header the convert removed, whose registry entry
and mixer-order row were still there, so the row left the head of the list and no id was added;
`create_stack` does the same ("As Logic makes one", below). Logic re-saved an earlier copy,
written with a new id and that row left, with every row, strip and table entry as written,
setting the new header's parent to the stack around it. With none out of use the strip is a new one numbered
after the highest `Sub`, one a flattened stack left in use included
(`stack-sub-after-flatten-after-logic`). Stacks nest two deep: with a stack inside a stack, Logic's
Create Track Stack is disabled for the outer header, for the inner header and for the tracks
inside it (read with the Track menu open, 2026-10-04), and a third level is not written
(`stacks.require_two_levels`). Logic's convert of a folder whose members are all their bus has (2026-11-04, `stack-convert-*-after-logic`):
a Mute lane on the folder goes to the reused aux's track with its Volume lane, and a lane of the aux's own
(a Pan lane) is dropped for the folder's; an insert on the folder's strip stays on that `Sub` strip, out
of use; a send to the bus from a track outside the folder does not stop the aux being reused; and with
the aux's own track inside the folder Logic makes a new aux on the next bus the header, moves that aux's
output to it and leaves the tracks on the bus the aux is fed from. Logic's Convert Folder Stack to Summing Stack on a folder that
holds a folder makes no summing stack: the save has no stack, and a first row bound to no object
that Logic shows as Not Assigned (`stack-convert-holding-folder-after-logic`); `stacks
--convert` refuses such a folder. A member's stack index is not a
reliable folder tell around summing stacks: Logic's Flatten then Create Summing leaves members at
the old Sub number (`stack-summing-logic`), and top-level summing members on hand carry one more
often than not. The project word at `+42` is 0 on Logic 12.3.1's saves and 3 on 12.4's, which
rewrites it on every channel record. Flatten Stack takes out the header's arrange row alone
(`stack-folder-flattened-logic`, `stack-summing-flattened-logic`, against the saves before
them): the members' rows come up a level with the header's own parent pointer — cleared at the
top level and under a folder (`nest-flatten-after-logic`, `stack-flatten-in-summing-after-logic`), the
outer summing header's for a summing stack inside one (`stack-flatten-inner-summing-after-logic`,
2026-11-04) — and all of them
selected (`+80` on each object, the first in the registry), the header object, its flat row,
its strip (in use), its table entry and triple stay, and so do the members' channel stack
indices and routing. Inside another stack the members' parent is cleared to 0 too, not set to
the outer header, and their stack index stays the inner `Sub`'s (`nest-flatten-after-logic`).
`stacks --flatten` (`stack_moves.flatten_stack`) writes the same, and Logic
12.4 re-saved a written flatten of each kind as written (`stack-*-flatten-*`).

Logic 12.4's Convert Folder Stack to Summing Stack (`stack-converted-to-summing-logic`, against
`stack-folder-logic`) is that flatten and then its summing creation over the same members: a new
header object (unnamed `Sum 1`) on the lowest free `Aux`, fed from the lowest free bus, the
members routed to it with the new header as parent and their stack index set to 0; the folder's
header object is gone while its flat row and table entry stay, the row moved up the
mixer-order list to just before the first row of a live channel object — first on a blank-born
project, after the rows of gone objects a tracking session's list already opens with
(`tracking-convert-after-logic`) — and its `Sub`
strip is left out of use (`+24`/`+25` cleared). The two `UCuA` records that save gained are
not the convert's: they are the Click instrument channel's Smart Controls archives, which any
Logic open-and-save adds to a project that lacked them (`stack-convert-lane-before-logic`,
saved untouched, has them). The folder track's Volume lane moves byte for byte into the new header's
automation folder, the old folder's left with its closing event (`stack-convert-lane-after-logic`),
and so do its Mute and Solo lanes (`stack-convert-mutelane-after-logic`,
`stack-convert-sololane-after-logic`);
a folder level off unity stays on the out-of-use `Sub` strip and the aux comes up at 0 dB
(`stack-convert-level-after-logic`), and a muted folder's mute stays there too, the aux
playing (`stack-convert-muted-after-logic`). `stacks --convert`
(`stack_convert.convert_to_summing`) composes the two writers, moves the lane and puts that
row where Logic does; Logic 12.4 re-saved a written convert with every row, object, route,
strip and table entry as written (`stack-convert-reuse-*`, `stack-convert-differ-*`,
2026-10-03; a copy with the row last and its entries off their place came back with the table
re-laid and the orphan entry dropped, `stack-convert-resave-logic`). It refuses a lane other
than those three, or an insert, on the folder's strip. Inside another folder Logic's convert
does the same: the new header's row and object sit under the outer folder, and the members and
the new `Aux` go to stack index 0 whether the inner strip carried the outer stack's number
(below) or 0 (`nest-convert-wrapped-after-logic`, `nest-convert-inner-after-logic`); ours
matches both channel for channel.

Logic's creation, against the save before it: the lowest free `Aux` stub comes into use —
in-use flags, stereo width, output word 0 and `Output 1-2`'s UUID, the bus's index in the input
word and its UUID as the input — with 90 at `+85` and `+119`, which an aux made by hand, fed from `Input 1-2`, has 0 in, on a new
strip as on a spare one that held 90 (`stack-new-aux-logic`, `mixer-d01-aux-by-hand-13-0-1-logic`,
`mixer-d02-aux-by-hand-none-spare-13-0-1-logic`);
the bus's own UUID is minted in place of the placeholder an unused bus carries
(`ee0000000000800080…`); each member's output word and destination UUID name the bus; the
members' rows go one level deeper with the header object as their parent, and their `+110` is
left alone (0 on a fresh track). That header object carries 2 and 250 at 10 and 12 bytes past its
name — bytes many track objects carry as 0, or as 2 with 250, 113 or 11, and whose meaning is not
decoded; Logic wrote 0 in both when it saved a header written with them, so they are written 0.
`stack-create --summing`
(`services/arrange/stack_summing.py`) writes the same through an aux track add that binds the lowest
free `Aux` stub (`channel_stubs.free_aux_stub`; a fresh `Aux` strip after the highest when none
is free), and its header's record reads as Logic's own, strip for strip; Logic 12.4 opened two
written stacks whose headers were fresh strips, showed the members under their headers, and
re-saved them with no channel record and neither header object changed (`stack-summing-ours`,
`stack-summing-resave-logic`), and re-saved two stub-bound ones, and one inside a folder, with
every row, route and stack as written (`stack-summing-stub-*`, `nest-inner-stub-*`, 2026-10-02).

**Where a summing stack's aux outputs, and when Logic makes none (Logic 12.4, 2026-10-03).**
Create Track Stack… (Summing) and Convert Folder Stack to Summing Stack read the members'
outputs. Members that share one output get a new aux that outputs there
(`stack-summing-shared-after-logic`: two of three tracks on Bus 1, `Aux 2` fed from Bus 2 and
sent to Bus 1), inside a summing stack as at the top level
(`nest-summing-in-summing-after-logic`); members on different outputs get one sent to Output
1-2, inside a summing stack too (`stack-summing-differ-logic`, `stack-convert-differ-*`,
`nest-summing-in-summing-differ-*`), so position never decides it. `stack_summing` writes both,
each changed channel record as Logic's but for the minted ids. When the members are all that
outputs to a bus and one aux is fed from it, Logic makes no aux: that bus's own aux becomes the
main track, with no output changed, its track moved to the header's place when it had one and
the folder's name gone (`stack-summing-reuse-logic`, `stack-summing-reuse-track-logic`,
`stack-convert-reuse-*`). Against the save before, that is one arrange row for the aux's own
object (a fresh row, the old one gone), the members' rows one deeper with that object as parent,
the object's colour its members' (16 from 5 and from 40 over tracks coloured 16,
`stack-summing-reuse-colour-*`; a tracking session's aux kept the colour it shared with its
members), and no channel record changed.
Its kind byte stays what it was — 0 on a blank-born aux, 128 on a tracking session's aux track
(`tracking-convert-after-logic`) — so a summing header is told by the rows under it, not by
being a grouping object; an aux in use has its object, its flat
row and its index-table entry already (Mixer > Options > Create Tracks for Selected Channel
Strips adds the row alone, `tracks-aux-track-logic`). `stack_reuse` writes it, at the top level
with the aux's own row at the top level; elsewhere it is refused. The gnoS bytes `+137`, `+222`
and `+232` and the song container's `+177` and `+218` also differ across these pairs and across
unrelated saves alike: view state, left alone. A
bus counts as shared only with a UUID of its own: Logic's output change to an unused bus gives
it one and brings the lowest free `Aux` into use fed from it (`route-out-bus-logic`), and so do
its sends (`send-bus-1-logic`, one aux per bus on `send-two-base-3-logic`). Over two members
on a bus still on its placeholder Logic sent the new aux to Output 1-2
(`stack-summing-placeholder-*`). `bus_return.use_bus` writes Logic's version (`route`, and
`apply-template` for a template bus nothing in the session would hear): the bus's
own UUID, every output, input and send that named the placeholder moved to it, and the aux
through `add_track(arrange=False)` — the stub bound stereo, an object (unselected, stamp step
0x42), a flat row, a sequence triple and its index-table entry, no arrange row. With no stub free
the strip is new and its fader at 0 dB, as Logic's is for a third send (`send-two-base-3-logic` to
`send-three-base-4-logic`), and Logic 13.0.1's save keeps it there (`send-third-level-ours-resave-13-0-1`, 2026-12-30); for an output, the strip Logic 13.0.1 made was read in the inspector's channel strip at 0.0 dB and not
saved (2026-12-29, Audio 2 to Bus 3 on `send-two-eq-ours-13-0`). On the
placeholder save it gives Logic's own (`route-out-bus-second-logic`): the same records by tag,
both track lists, the table's objects, and the four changed channel records byte for byte but
for the ids.

### Creating a stack (`logic stack-create`) — composed, not sampled

`services/arrange/stack_create.py` composes the measured pieces (Logic's own Create Track Stack
is saved and compared below, "As Logic makes one"). A folder stack is a kind-0 object bound to a `Sub N` strip, so a new
one gets: the highest folder stack's object cloned (a summing stack is never the pattern) (new id,
name, colour, its Sub number after the name, the channel index of `Sub N+1`, a minted stamp, fresh
UUID, the pattern's icon kept), a `Sub N+1` strip cloned from `Sub N` right after it (`+6 = N+1` —
Subs count from 1 there, Audio and Inst from 0 — the label, the object's UUID at `len-48`, no
destination or input), every later channel owner moved up by one and the count record's `+40` class
counted up; a header row where the first member sat, expanded, the member rows behind it with `+14 =
1` and their channels' `+110` stack index set as a drag sets them; and the flat row, sequence
triple, index-table entry and two `gnoS` entries exactly as a track add writes them; the header
ends up selected. **Confirmed in Logic 12.3.1 on 2026-09-02:** a stack made from two aux tracks
on a copy of the Mix template opened as a folder holding both.

**As Logic makes one** (its own Create Track Stack, six saves 2026-10-04/06, `stack-sub-*-after-logic`,
`nest-inner-folder-logic`, `stackid-*-logic`): the members' `+38` parent pointers stay as they were
and the header takes that pointer — the summing stack they sit in, 0 inside a plain folder or at
the top level — and every folder header Logic made is coloured 20 (`FOLDER_COLOUR`). The header's
object id is the lowest id of an object that is gone: Convert Folder Stack to Summing Stack and
Delete Track leave a removed object's registry entry with a zero UUID, park its index-table
entry at the low indices with its sequence triple kept — each deletion appends its ids after the
ones parked before: a deleted folder's member at 1 and its header at 2, the next deletion at 3 (`gone-d1-logic`,
`gone-d2-logic`) — and park its mixer-order row at the head of the list in the same order. The
next object Logic makes takes the lowest gone id wherever it is parked, re-stamps the registry
entry, moves the table entry to its place and renumbers the triple, and the parked row leaves
the list: `stackid-c2-logic` took 100, `stackid-s3-logic` 112, and with three gone a new track
took 104 (`gone-d3-logic`) and a new folder header 108 from index 2 over 112 at index 1
(`gone-d4-logic`); with none gone, the next multiple of four past the highest, with a new entry
(`stackid-s1-logic`'s Audio 4 and 5 at 104 and 108, `stackid-s2-logic`'s header at 112).
`stack-create` and `add-track` do the same (`stack_ids.free_object_id`,
`registry.register_object`, `sequence._plan_reuse`), reproducing `stackid-s3-logic`,
`stackid-s2-logic`, `gone-d3-logic` and `gone-d4-logic` row for row, object for object, entry
for entry, the reused id's sequence triple and registry entry included; `add-track` reuses only
what is measured — an audio track on a deleted track's id (the kept triple reads 9 at `+39`) —
and takes the next id past the highest for an aux or an instrument track, or on the id a
converted folder left. The kept triple does not say which kind of track left it: in every save
holding both, an audio and an instrument track's triples always differ only in their ids and
index, and a deleted object's UUID is gone from every record. Logic's choice ignores the kind
as well: a new audio track took 104 where the deleted track was an instrument (`gone-i1-logic`,
`gone-i2-logic`), and a new folder header 108, a deleted audio track's. `add-track` reproduces
the instrument case row for row and strip for strip (a stereo track on mono stubs takes a fresh
strip, below). Logic 12.4 re-saved two folder stacks written by this rule — one at the top level,
one inside a summing stack — with every row, stack, strip, parent and table entry as written
(`stackid-written-*`, 2026-10-06); its load set one byte (+80) on the metronome's channel record.

**Logic 13.0.1's own Delete Track and New Track With Duplicate Settings, one save a step** (2026-12-23). The
saves read as Logic's window listed its tracks after each step. Deleting an audio track, an instrument track
and one of a summing stack's two members takes that track's row and leaves the others in their order, the
stack with the member left (`gone-t01-base-13-0-1-logic` to `gone-t04-in-summing-13-0-1-logic`). A double is
the row under its original, inside the stack and the group its original is in, on a channel strip of its
own that holds the original's plug-ins, sends, fader and pan (`dup-a01-base-13-0-1-logic` to
`dup-a06-group-13-0-1-logic`). A track the user had named gives its name to its double (`Keys`, `+45` bit 0 of its
object set); the four audio tracks with Logic's own names have doubles named for their new channels. What each record
of the double takes from the original is at the head of `services/arrange/duplicate_track.py`. Logic put the
instrument's double on the strip and object of its metronome, free in a blank-born project; `add-track --duplicate`
gives it a new strip. Logic 13.0.1's save of a copy with five doubles of ours kept every record and every arrange
row's id; it gave the five rows that end the mixer-order list, the ones after the row of the instrument double's new
strip, a new id each (`+24`, 16 bytes, a version-1 uuid) and fourteen `karT` records that have no payload a new slot
number, and wrote the sequence that lists those slots in another order. Its save of its own five duplicates
kept ids, slots and order (`dup-five-ours-resave-13-0-1`, `dup-a06-group-resave-13-0-1`, 2026-12-23, one
open each); why it makes those five ids again is not read. A channel strip reference (`UCuA` at the property key, 192
bytes) ends with an id no other channel's has: Logic 13.0.1's save of a double that carried its original's kept every
other reference's id and made one of the two that shared one new, and its save of a double with an id of its own kept them all
(`mix-04-double-ours-resave-13-0-1`, `mix-04-double-fixed-ours-resave-13-0-1`, 2026-12-23, one open each).
A plug-in that holds a Compare copy: Logic's own double has the original's record up to the end of its state with
`+150` 0, a new id and no copy (`dup-compare-13-0-1-logic`, three effects); `add-track --duplicate` keeps the copy and
`+150` under a new id. Logic 13.0.1 opened four such doubles with no alert — three of its effects, an Audio Unit, an
effect on an instrument's strip, an instrument — and saved every plug-in record and the Smart Controls archives of each
double as written, the window bit of `+151` aside (`dup-compare-ours-resave-13-0-1`, `dup-compare-au-ours-resave-13-0-1`,
`dup-compare-inst-ours-resave-13-0-1`, `dup-compare-es2-ours-resave-13-0-1`, 2026-12-23, one open each). Where a
double's plug-ins carried their original's ids, Logic's save gave the double's new ones and kept the copies
(`dup-compare-shared-ours-resave-13-0-1`). In each of those saves whose original had a mappings archive, Logic wrote the
original's two Smart Controls archives as a strip's with nothing mapped (303 and 907 bytes), as its save of its own
double did (`dup-compare-resave-13-0-1-logic`); the one original with a layout archive alone kept it. Why is not read.
The mixer-order list's `qeSM` counts its rows as the song's does, 60 for each after the first;
Logic raises it with each track, and `add-track` leaves it, which Logic's re-saves of our copies put right with every row
kept (`nest-inner-ours-resave-logic`, `add-track-opening-12-ours-resave-13-0-logic`).

**A stack inside a stack** (Logic 12.4's own Create Track Stack over two of a folder's three
members, 2026-10-02, `nest-inner-folder-logic` and `nest-inner-summing-logic`): the header's row
takes the members' depth and theirs go one deeper. A folder's new `Sub` strip keeps stack index
0 and its members take the new Sub number; no parent pointer is set. A summing header's object
takes the enclosing stack's object as its parent, its `Aux` strip keeps stack index 0, and the
members keep the enclosing Sub's number and take the header as parent. `stack-create` writes
both from direct members of one stack; Logic showed an outer folder holding a written summing
stack and a written folder, and re-saved every row, route and stack as written
(`nest-inner-ours`, `nest-inner-ours-resave-logic`). With the Sub header itself selected Logic
wraps the stack in a new one (`nest-stack-in-stack-logic`), which is not written. There the inner
`Sub` strip takes the outer stack's number at `+110` and its members keep the inner one; a folder
made inside a folder (`nest-inner-folder-logic`) leaves its strip at 0.

**The pattern.** The structures come from the session's highest-numbered folder stack; a
session with none takes Logic's own first stack, packaged (`stack-folder-12.3.1.json`,
`stack-summing-12.3.1.json`). A new `Sub` strip carries the project's own words (`+28` to
`+42`): Logic rewrote `+42` on two strips written with the pattern's.

### The writers — atomic pieces, and the commands over them

Every write is one function on `bytes` that validates its input and output, so an
orchestrator can chain them in any order. The pieces a new track or stack is made of:

| module | what it owns |
|---|---|
| `recbuild.py` | a record header over a new payload; owner/key/slot restamps; UUID minting |
| `tracklist.py` | `karT` runs, the arrange and flat lists, a new row, renumbering |
| `sequence.py` | the `qeSM`/marker/`qSvE` triple and the index table (`plan_sequence`) |
| `table_index.py` | each table entry's index as its object's place in mixer order (`sync_indices`, `index_errors`) |
| `registry.py` | the two `gnoS` entries and the selection fields |
| `channel_alloc.py` | binding an `Audio N` stub; a new `Inst`/`Sub` channel; owner shifts; the count record |
| `environment.py` | object cloning, the next object id, parent and colour |

The capabilities over them, one command each: `addtrack.py` (`add-track`), `stack_create.py`
(`stack-create`), `reorder.py` (`reorder`), `environment.set_colour` (`colour`),
`environment.rename_track` (`rename`), `stacks.set_hidden` (`hide`), `routing.py` (`route`),
`sends_write.py` (`send`), `transplant.py` (`transplant`, `bypass`), `stripsave.py`
(`strip-save`), `transplant.remove_slots` (`clear-slots`), `levels.py` (`levels`),
`stacks.move_to_stack` (`stacks --move`). The CLI
side is `_apply.py` (channels) and `_apply_tracks.py` (tracks) over `_edit.edit_copy`, which
copies the project — the whole folder when the bundle has an `Audio Files` sibling, so the
recordings come along, and without `Alternatives/*/Autosave`, which Logic would offer on open
in place of the edit — and runs one step over every ProjectData; the input is never written.

### Track header components — `DisplayState.plist`, not ProjectData

The arrange window's header configuration (the `Track Header Components` submenu / Configure
Track Header popover) lives in the 312-byte `ArrangeCLgUserData` blob under
`screensetDictArray[0]/layoutDictArray[0]/docwWindowState/udataArrange` in
`Alternatives/NNN/DisplayState.plist`, and again as the same blob inside `DisplayStateArchive`.
Measured on seventeen Logic 12.3.1 saves of one project, one component toggled per save
(2026-09-04), and again on seventeen saves of a blank project (2026-09-12): every bit the same
on both, the width formula corrected by the second set. Each save changes exactly one bit and
the width:

| offset | meaning |
|---|---|
| `+38` | u16 header width in pixels: the name column's width plus the shown components' widths (On/Off, Mute, Solo, Protect, Freeze, Input Monitoring 22 each; Record Enable 26; Volume 128; Pan/Send 25; Control Surface Bars 5; Track Numbers 12; Track Icons 30; the rest 0), never below 180. The name column is per project — 109 on the first project measured, 33 on a blank one — and is stored nowhere else, so the writer takes it from the file's own width |
| `+58` | bit 3 = Track Numbers **hidden** |
| `+68` | bit 1 Volume, bit 2 Pan/Send, bit 3 On/Off, bit 4 Groove Track, bit 5 Track Alternatives (set = shown) |
| `+70` | bit 0 Mute, bit 1 Record Enable, bit 2 Solo, bit 3 Track Icons, bit 5 Additional Name Column, bit 7 Input Monitoring, bit 8 Track Protect, bit 10 Freeze, bit 12 Color Bars (set = shown); bit 14 Control Surface Bars **hidden** |

ProjectData does not change with a toggle. `services/stream/header.py` reads and writes the set
(both files, width recomputed); `logic header PROJECT` prints it, `--show/--hide NAME` and
`--from OTHER` write a copy. The writer reproduces Logic's words and width on all sixteen
toggles, and a written set opened in Logic showing every component as set (2026-09-04).

### Control bar and display — `DisplayState.plist`, not ProjectData

The set the main window's control bar shows (Customize Control Bar and Display…) lives in
each alternative's `DisplayState.plist` under `screensetDictArray/layoutDictArray/
docwWindowState/transportLayoutDict`, mirrored in `DisplayStateArchive`. Five lists of
button ids, one per column of the popover; a control that draws two buttons carries two ids. A
list keeps the order it was stored in, and a newly ticked id lands after the last present id
of lower canonical rank (at the front when none is lower) — so two projects can hold the same
set in different orders and both draw the same. Measured on fifty Logic 12.3.1 saves of one
project (2026-09-04) and fifty of a blank project (2026-09-12), one control per save; the
second set corrected MIDI Activity's rank, which the first project had stored out of order:

| List | ids |
|---|---|
| `CLgTransportBtnsViewLeft` | 100 Library, 101 Inspector, 102 Quick Help, 103 Toolbar, 104 Smart Controls, 105 Mixer, 106 Editors |
| `CLgTransportBtnsViewRight` | 107 List Editors, 108 Note Pad, 109 Apple Loops, 110 Browsers |
| `CLgTransportBtnsTransport` | 6-10 Go to Beginning / Position / Left Locator / Right Locator / Selection Start, 1-5 Play from Beginning / Left Window Edge / Left Locator / Right Locator / Selection, 11 Rewind, 12 Forward, 13 Stop, 14 Play, 15 Pause, 16 Record, 50 Free Tempo Recording, 17 Flashback Capture, 35 Skip Cycle, 38 Cycle |
| `CLgTransportBtnsDisplay` | 18 Positions, 19 Locators, 21 Tempo, 22 Time Signature, 23 MIDI Activity, 24 Performance Meter, 20 Sample Rate / Buffer Size, 46 Varispeed, 51 Key Signature, 52 the Left/Length radio (absent = Left/Right) |
| `CLgTransportBtnsModus` | 30 Master Volume box, 53 with it = its popup on Output Meter, 44 Sync, 42 Replace, 39 Autopunch, 40+41 Set Punch In/Out by Playhead, 25 Software Monitoring, 26 Auto Input Monitoring, 28 Pre Fader Metering, 29 Low Latency Monitoring, 31+32 Set L/R by Playhead, 33+34 Set L/R Numerically, 36+37 Move Locators by Cycle Length, 46 Varispeed (again), 47 Tuner, 43 Solo, 48 Count In, 45 Metronome Click |

The LCD's own mode (the chevron menu, or the popover's Display popup) is
`udataTransport/DisplayMode`: 0 Custom, 1 Time, 2 Beats, 3 Beats & Time (Large), 4 Beats &
Project (Large), 7 Beats & Project, 8 Beats & Time; `CLgTransportDisplayMode` is the popover's
copy of it, synced when the popover opens. `UseSMPTEViewOffset` sits beside it. The toolbar's
own set is the separate `actionBarLayoutDict`, below.

`logic controlbar PROJECT` reads it; `--out DIR --from OTHER` copies the whole bar and LCD
mode onto a copy, `--show/--hide NAME` switches controls by name (`services/song/controlbar.py`
writes both files, lists re-sorted the way Logic keeps them). **Confirmed in Logic 12.3.1 on
2026-09-04:** a bar copied from the fifty-first save onto the base project came up with that
set.

### Toolbar — `DisplayState.plist`, beside the control bar

The row under the control bar (Customize Toolbar…) is `docwWindowState/actionBarLayoutDict/
CLgActionBarBtns`, one list of button ids, mirrored in `DisplayStateArchive`; whether the row
shows at all is `docwWindowState/transportBarRows` (1 = control bar alone, 2 = with the
toolbar). Every id was pinned on seven Logic 12.3.1 saves of one project (2026-09-07 — one
with every button on, one with the fourteen a template never shows, and five with the boxes
whose position down the popover's columns has bit N set): in the order Logic writes them, 8 Bounce,
21 Move to Track, 13 Export, 29 Move to Playhead, 7 Import Audio, 52 Nudge Value, 14 Groups,
30 Lock/Unlock SMPTE, 44 Group Clutch, 33 Repeat Section, 40 Automation Quick Access, 34 Cut
Section, 36 Learn, 35 Insert Section, 63 Articulation, 22 Insert Silence, 4 Track Zoom, 61 Note
Repeat, 58 Shuffle, 62 Spot Erase, 46 Previous/Next Marker, 16 Split by Playhead, 15 Set
Locators, 17 Split by Locators, 45 Zoom, 38 Crop, 6 Colors, 20 Stretch to Locators, 18 Remove
Silence, 19 Join, 39 Bounce Regions. The order is the popover's reading order, not the row's:
a template's own list came in another order and drew the same. **Confirmed on 2026-09-08:**
a set written by `logic toolbar --out DIR --show Crop --show Bounce --hide Colors` came up in
Logic as those eighteen and was re-saved with the list unchanged. `--from OTHER`
copies another project's set and row flag; `--row show|hide` is the flag alone;
`apply-template` copies the template's along with the control bar.

### Logic's own settings — `com.apple.logic10.plist`, not the project

Some of what a template seems to carry is not in it at all. The pointer becoming a marquee
over the lower half of a region and a fade tool at its edges is Logic Pro > Settings >
General > Editing (*Fade tool click zones*, *Marquee tool click zones*), one setting for the
whole machine, stored in `~/Library/Preferences/com.apple.logic10.plist` as
`FadeToolClickZones` / `MarqueeToolClickZones` (with `TakeClickZones` for Quick Swipe). Every
project on the Mac behaves the same; nothing in the bundle changes with them (checked: the
Mix template's files hold no such key).

`logic prefs` reads the settings `services/song/prefs_table.py` names, key by key through
`defaults` (the whole-file XML export needs its control characters stripped first);
`--pane View` lists one pane, `--set 'Marquee tool click zones=on'`, `--apply FILE` and
`--export FILE` write and carry a set, and `--controlbar-from PROJECT` makes a project's
control bar the default for new ones (`CLgTransportDefaultConfiguration`, the same five lists
a project carries). Writes go through `defaults write` and are refused while Logic runs,
since Logic writes its own copy back on quit; a copy of the file is taken first.
`LOGICXKIT_LOGIC_PREFS` points the file reads at a copy instead of Logic's own.

The table holds 150 settings over every pane of the window, each pinned by changing that one
control and closing the window — the close is when Logic flushes — then diffing the
preferences (General > Editing on 2026-09-05, the rest on 2026-09-08, driven through the
accessibility tree). What the keys look like, by kind:

| Kind | Example | Stored as |
|---|---|---|
| bool | `FadeToolClickZones` | a boolean; keys ending `_n`, `Disabled`, `Hide…`, `Lock…` hold the box *unticked* |
| int, float, str | `UndoSteps`, `DimLevel`, `MyInfoComposerName` | the number or text; `GlobalMIDIDelay` is in microseconds, `VideoToSongAdjust` 16 per frame |
| choice | `RightButtonFunction` | the item's index — or its own value where measured: `MaxAutoBackups` the count, `SampleAccurateAuto` -1/0/1, `RecOptMidiCycle` 1/2/8/4/5/9, `LevelMeterReturnSpeed` the dB/s as a negative float, `NSRecentDocumentsLimit` absent for System Default |
| bit | `MIDIResetExternalInstruments` | one byte of flags (0x01 Control 123 … 0x80 Pitch Bend), sign-extended, so all-but-two reads -4 |
| databit | `Automation.WriteBits` | a 16-byte blob; byte 1 holds Volume 1, Pan 2, Mute 4, Send 8, Plug-in 16, Solo 32 |

Two popups are pairs of booleans rather than one key: what happens to the open project when
another opens (`AlwaysCloseDocumentWhenOpeningAnotherOne_n` + `AskToCloseDocument_n`) and
the track and marker colour modes (`AutoColorCST24`/`96`, `AutoColorMarker24`/`96`). Not
carried: Audio > Devices (never touched), Plug-in Delay Compensation (Logic asks "Are you
sure?" first), Software monitoring and MIDI Sync's two "All" boxes (the close flushed
nothing), the sliders that would not move, and every Control Surfaces control — those live in
`~/Library/Preferences/com.apple.logic.pro.cs`, Logic's own binary file, not a preference
domain. The crossfade sliders write `CrossfadeSettings.LeftTime`/`.LeftCurve` with a derived
`.TotalSamples` beside them, so the table leaves all three to Logic.

### `apply-template` — the orchestrator over the writers

`logic apply-template TEMPLATE SESSION --out DIR` (`--plan` to only print) pairs the
template's tracks with the session's (`services/mixer/pairing.py`: the Environment object id first —
sessions cut from a template keep them — then the mixer label, then a unique name), plans the
difference as ops, and runs them in order through the atomic writers, each validated:
structure (tracks to add, stacks to make, rows to move into stacks, arrange order), then the
track fields (name, colour, hidden), then the channel fields (width, plugin chain, strip
reference, output, input, sends, fader and pan). What no writer can do — remove a track or
its slots or sends, move a row out of a stack, add an aux — is listed as refused, not
guessed. `--keep-levels` leaves faders alone; `--skip chains,refs,...` leaves out kinds;
`--track NAME` / `--stack NAME` restrict it to those rows (a stack's members), which is how a
mix template lands on the drums alone. Where the template channel carries no slots the
session's are removed (`clear-slots` does the same by hand). On
the sessions on hand the plan is fields only: every one was cut from the Recording
template and still pairs every row by object id (`orchestrators/apply_template.py`).

**Old projects and alternatives.** A project saved by Logic Pro X reads with no track names (its
Environment objects are not found); opening a copy in Logic and saving rewrites only the *active*
alternative in the current layout — switch to each other alternative and save it too, or remove the
stale ones in Edit Alternatives. Such a save has no `ArrangeCLgUserData`, so the header copy is
skipped with a note. One map serves every alternative of a project: it is drafted from the first
alternative, which must fit or nothing is written, and a later alternative whose tracks the map does
not name is left as it was, byte for byte, with a note. Converted 2026-09-08: a 10.4.4 project and a
12.3.1 one carrying a 10.4-era alternative.

A project of another lineage is refused (across lineages the label rule pairs whatever shares an
`Audio N`) unless a **map file** says how its tracks pair: `--propose-map FILE` drafts one from the
names — same name, then a numbered prefix with the DI preferred (`Guitar 1` -> `Gtr 1 DI`), then
shared words, kinds never crossing — with a confidence per line for a person to correct; `--map
FILE` applies it, pairing only by the map, object id and exact name. The map's keys are resolved to
object ids once, against the session as given, so a `Name (Sub N)` key still pairs after the run's
own stacks renumber the Sub strips. Session tracks mapped to `(none)` are left alone — no rule may
claim them, not even a matching object id; template tracks nobody maps to are added where a writer
can, and the rows an earlier structural round made stay paired with the template row they stand for
(object id, not name — a new `Drums` aux beside a legacy `Drums` aux would otherwise be added again
every round). A session stack counts as the template stack its header pairs with, whatever it is
called.

**Confirmed on the legacy songs (2026-09-04):** each migrated onto the Mix template — the drum,
MIDI, bass, guitar and vocal stacks made, every template track added, chains, references, routing,
sends, levels, colours and hidden rows applied — and Logic's own re-save of each returned the
identical row list. What stays refused: sends the legacy session has and the template lacks (never
removed), and inputs past the session's count. Groups follow the template (see Groups). Three things
a legacy migration has to get right: **slot keys** — some projects start their plugin slots at key
2, not 4, and the 2020 song did so with a channel carrying three sends, so key 2 was a send and a
slot at once; `apply-template` first moves every key from the slot base up by two on that collision,
as Logic's own re-save of that song did (`services/mixer/slotkeys.py`). A project born in Logic 12.3.1
also sits at base 2, with no collision, and Logic keeps it there — it undid a rebase forced on a
blank project (2026-09-12), so the move is never applied without the collision. Every slot writer
reads the project's own base (`slot_index_base`, a majority vote over its native chunks and XML AU
states), so a transplanted chain replaces the old one instead of sitting behind it (Logic loaded
both: two amp sims in series, two drum instruments on one channel, prompts for plugins the old chain
used). The rebase also stamps the base into the count record (`+60`, a u8: Logic 12.3.1's save of a write that had left it at 2,
`legacy-migrate-fixed-logic`, reads 4) and into every channel record: the u16 at +28 of a channel's
`OCuA` is the slot base it was written with, 2 or 4 to match the slot keys, and left at 2 under keys
that sit at 4 Logic drops the plugin at slot 0 on any channel that also carries three sends. Stamped
4, the same file keeps them, and the 2020 song migrates in one pass (2026-09-06). A third send
written into a base-2 project collides the same way — Logic dropped the Channel EQ in slot 1 of four
channels apply-template gave a third send — so the send writers move the project to base 4 first,
each send ahead of the slots (`legacy-migrate-fixed-*`, 2026-09-24); **send destinations** — a
send's `+20` counts from the project's device input count, not from 31 (`sends.send_base`);
**mixer-only returns** — a legacy song returns its buses through auxes that have no arrange track,
and once a template aux track returns the same bus the old return is silenced (`return` op: input
cleared, slots removed), or every bus plays twice; **unfed auxes** — a template aux with no input
(the instrument-fed Drums MIDI outputs) now clears the input of its session twin instead of leaving
the aux-add default of `Input 1-2`, a live hardware input; **instrument outputs** — the Drums MIDI
auxes take the drum instrument's hi-hat, overhead and room outputs (see "Instrument outputs" below),
and a legacy aux taking the same output is unbound. The map file also takes `+`/`-` lines: template
tracks nobody maps to are listed with `+` (added) and a `-` leaves one out — the MIDI-drum songs
leave the drum audio tracks out and alias their legacy Drums stack to the template's Drums
MIDI stack. A send is a 76-byte record; a project whose plugin slots start at key 2 carries kilobyte
slot records under the send keys, and `read_sends` leaves those alone.

### Stack membership is positional, and the pointer confirms it

A stack owns the tracks that **follow it in the arrange list**, up to the next stack — or up
to the first aux/output row with stack index 0 that is not switched off (`0x20000000`; the trigger
auxes inside Drums MIDI carry that bit; the aux tracks after Vox do not). Dragging a track in
does three things, all of which `move_to_stack` reproduces:

1. the arrange row moves into that stack's span (measured: a guitar track went position 33 -> 22,
   landing among the overheads; a room mic 24 -> 27, landing among the bass tracks)
2. `ivnE+38` is stamped with the stack's object id (u32) — 192 for a Drums folder whose own
   object id is 192, 196 for Bass
3. the track's mixer channel gets the stack's Sub number at `+110`

What it does not reproduce: a real drag also bumps index tables in two `qSvE` records —
unmeasured, so a moved copy is verified in Logic before it is trusted. Tracks that were never
dragged read 0 at `+38`, so the pointer confirms membership without establishing it.

**Adding a track is solved** (`logic add-track`, audio; see "What a track add writes"). A track
is far more than its two records: the flat-list row, the sequence triple, the index-table entry
and the two `gnoS` registry entries all have to exist and agree.

### Channel fader, pan, mute and solo — `OCuA`

| offset | meaning |
|---|---|
| `+6` | the channel's own number (`0` is "Audio 1"); label at `+60`, NUL-padded |
| `+116..119` | fader as u32, **8.24 fixed point**; `+85` and `+119` repeat its integer part (0-127) and all three must agree, and do on every record measured. `levels` copies the exact value |
| `+89` | pan 0-127, 64 centre; Logic displays it as `byte - 64` |
| `+90` | bit 0 mute (`mute-audio-1-logic`); bit 1 on every channel a solo elsewhere silences, a muted one included |
| `+88` | bit 0 solo (`solo-audio-2-logic`); bit 2 on Master and Output 1-2 while a solo is on; bit 1 unread, set on two channels of a blank project |

Verified against Logic's mixer, byte -> dB: 47 -> -11.3 · 60 -> -7.1 · 90 -> 0.0 · 92 -> 0.4 · 94 ->
0.8 · 99 -> 1.8 · 110 -> +3.4. The taper is the send knob's law, `dB = 40 · log10(position / 90)` on
the 8.24 word at `+116`: Logic 12.4 saved fader steps showing −16.6, −6.4, −5.3 and 2.7 dB as
exactly the law's words (`fader-step-*`, 2026-10-02). The fader moves in 234 steps and its readout
works on them: where a step sits between marks the label is the mark below — the step shown as −6.0
stores −5.98 dB — and a level written between steps, which Logic keeps as written, reads up to 0.1
dB low (an exact −6.0 reads −6.1; −5.3, a step, reads −5.3). A folder stack's fader is its `Sub N`
strip's — confirmed in Logic on 2026-09-01 (Drums at 60 read -7.1, Guitar at 110 read +3.4, nothing
else moved). Some channels — Auxes, Insts, Output — carry an **all-zero UUID sentinel** instead of a
real one, so a clone must leave it alone.

## `strip-save` — export a channel as a `.cst`

```bash
bin/run logic strip-save "Song.logicx" --channel "Audio 1" -o "/path/to/Kick.cst"
```

Logic's own *Save Channel Strip Setting as…* is the channel's `OCuA` record plus every `UCuA`
satellite (slots, sends, properties), owners zeroed, `+8..9` set to the marker `0x1235`,
`+112..113` a value Logic mints, then a constant 14-byte `OCuA` stub with owner 1. Measured
against a strip Logic saved from the same channel at the same moment: byte-identical once
the minted id and the provenance name (Logic writes the label from *before* the save renamed
it) are supplied. Plugin slots were identical without help. Never writes into the library.

## `pst` — single-plugin settings, no routing attached

```bash
bin/run logic pst config/example-psts.json      # add --overwrite to replace existing
```

A `.pst` is exactly **one GAMETSPP chunk at offset 0** — no `OCuA` header, no sends, no output bus.
That makes it the surgical alternative to a `.cst`: loading a channel strip setting replaces the
channel's whole routing, while loading a `.pst` into a plugin slot changes only that plugin. For
applying tracking values to an existing mixer (buses especially, where no donor strip exists at all)
this is the safe path. Presets are built by patching Logic's own factory `#default.pst`, so length
and trailing internal state stay exactly as Logic writes them.

Spec: `{"output_dir": …, "presets": {"<name>": {"eq": {…}, "comp": {…}, "limiter": {…}}}}` — each
plugin lands in its own Logic folder (`Channel EQ/<name>.pst`, `Compressor/…`, `Limiter/…`).
Existing files are never overwritten unless you pass `--overwrite`.

**Limiter** parameters (index == Apple's own `parameterID`, from Logic's `Limiter.plist`):
`[1]` Gain dB · `[2]` Lookahead ms · `[3]` Softknee · `[4]` Release ms · `[5]` Output Level dB ·
`[6]` Gain Reduction · `[7]` True Peak Detection · `[8]` Mode (0 Legacy, 1 Precision; confirmed by one
save of the popup in Logic 12.4, 2026-10-30, kept as Logic 13.0.1's save of it, `master-lim-mode-logic-13-0-1`; the
Controls view has no Softknee row).

## Usage

```bash
# build all strips defined in a spec into its output_dir
bin/run logic build  config/example-strips.json

# replace .cst files that already exist (without this they are kept)
bin/run logic build  config/example-strips.json --overwrite

# round-trip check a spec without writing files
bin/run logic verify config/example-strips.json

# dump a strip's EQ/Comp params (human readable)
bin/run logic decode "/path/to/Some Strip.cst"

# emit a JSON spec entry from an existing strip (for editing + rebuild)
bin/run logic decode "/path/to/Some Strip.cst" --json
```

⚠️ **`build` writes into Logic's own library by default.** A spec's `output_dir` is never
resolved against the process's working directory: an absolute (or `~`-prefixed) path wins, and a
**relative** one hangs off the strip root, which defaults to `~/Music/Audio Music Apps/Channel
Strip Settings` — Logic's live channel-strip library. Give an absolute `output_dir`, or set the
spec's `strip_root` (or `LOGICXKIT_STRIP_ROOT`), to write anywhere else. An existing `.cst` is
kept and reported as skipped unless you pass `--overwrite`, which replaces it. `pst` resolves
the same way against `output_root` / `LOGICXKIT_AUDIO_MUSIC_APPS`.

Then in Logic: right-click a channel strip → **Load Channel Strip Setting…**

## `chains` — apply native tracking chains to a project

```bash
bin/run logic chains <project> --out <dir> --config config/example-chains.json
```

When the chains to copy live in a mix session rather than in saved strips, `tracking-chains
PROJECT --out DIR` derives them in place: each third-party slot becomes Logic's own of the same
family through the translation maps, with its settings, side chain and lanes carried; a
plug-in with no native analogue is removed and a native carrying lookahead is bypassed. What
comes out is a project, so Logic can save it as the tracking template.

Copies a project (APFS clone, so a multi-GB song folder with its `Audio Files` sibling is
instant and costs no disk) and gives its channels native low-latency chains. **This is the
command that actually changes what a channel sounds like** — see "References are labels, not
loaders" above for why repointing a `.cst` reference does not.

Channels are matched by the channel-strip **reference** they carry (`Kick In.cst`), so one
config works across every session regardless of channel numbering. Donors are cloned from the
target project itself wherever possible, which keeps the class version right automatically.

### `--verify` — Logic's Controls views as the second oracle

```bash
bin/run logic chains <written copy> --config config/example-chains.json --verify
```

`chains` checks what it wrote with the float decoder that wrote it, so an offset wrong in both
directions passes. `--verify` reads the written copy back through Logic itself: it opens the
bundle in Logic Pro, clicks each chained channel (or each `--track`), opens every slot on the
inspector strip, switches it to the Controls view and reads each row's label and display, then
closes the project without saving (`tools/driver/controls.py`, through `axdump.swift`,
`axact.swift` and `click.swift`; a wheel ships no driver, and the command refuses off macOS or
without one). Each slot's rows are compared with what the measured tables decode from the
file's bytes: a number to the display's precision or 0.2 %, a choice by name, a checkbox by
0/1; a label the view repeats without its band (the Multipressor's four Response rows) pairs
with the table's `Band N …` parameters in the order both list them. One line per slot says
matched, or names the rows that differ with both values; a row the view does not show is
counted, not judged. Exit 0 when every slot matches.

Run on the mastering example applied to a blank public project (2026-10-06): Linear Phase EQ
35 of 36 rows agree, Multipressor 52 of 53, Adaptive Limiter 6 of 6, Limiter not compared (no
table). The two that differ are display curves the tables do not carry: the file's Peak 3 Q
0.8 shows as 0.79 and Band 1 Comp. Ratio 2.5 as 2.511, so a channel-keyed chain's raw value
lands a grid step off where `--set` would have snapped it. A copy with one value moved in the
file matches too — Logic shows the moved value — so the oracle catches a wrong word, not a
wrong value: with two Channel EQ indices swapped in the table it named both rows (file 100,
Logic shows 75 Hz; 2026-11-04). The chain-by-reference example ran on a library setting Logic
loaded (`strip-reference-library-logic`): the three slots matched row for row, and Logic's
re-save of the copy is `strip-reference-chains-resave-logic`.

### Where values come from

A chain naming a `strip` takes **every parameter float** from that saved `.cst`, verbatim.
A strip built only from native plugins already *is* a low-latency chain, so the tracking-specific
change is bypassing whichever of its plugins carries lookahead. Deriving a curve from a JSON
description instead gives audibly different EQ: a description rounds a surgical narrow cut into a
generic one and widens the Q, so the built chain does not match the strip it names.

A JSON `eq`/`comp` block is the fallback for a channel with no native source anywhere — one whose
strip is entirely third-party, or a bus carrying no native dynamics. Setting both on one chain is
refused as ambiguous.

The whole float array is copied, not the 33/14-float prefix `build_eq`/`build_comp` emit: the
per-instance id lives past the chunk, so every float in it is a parameter.

Donor and strip play different roles — the donor supplies a record of the project's own class
version, the strip supplies the values. Take a donor verbatim and a **factory** plugin lands in
the project instead of the strip's, with every slot count and structural check still passing.

Config shape:

```jsonc
{
  "strip_root": "~/Music/Audio Music Apps/Channel Strip Settings",
  "donors": {                                  // plugins present in no session
    "gain_invert": { "cst": "…/Snare Down.cst", "type": 183 }
  },
  "chains": {
    "Snare Down.cst": {                        // keyed by the reference the channel carries
      "label": "Snare Btm",
      "strip": "Track/Tracking/Drums/Snare Down.cst",   // values, verbatim
      "pre":   ["gain_invert"],                // slots ahead of the EQ
      "env":   true,                           // Enveloper between EQ and compressor
      "bypass": ["env"],                       // inserted, but off — lookahead is latency
      "post":  []                              // slots after the compressor
    },
    "Vox - Lead.cst": {                        // no native source exists for this one
      "label": "Vox",
      "eq":   { "hpf": {"freq": 90} },
      "comp": { "circuit": "VintageVCA", "threshold": -19, "ratio": 2.5,
                "attack": 22, "release": 140 },
      "_invented": "this channel's strip is entirely third-party — this chain is derived"
    }
  }
}
```

A `pre`/`post` slot whose plugin the strip also has takes the strip's values; one the strip
does not have (an FX-return reverb) keeps the donor's dialed values. Adding a plugin is a
config edit, not a code change.

### Class-version retargeting (derived — verify before trusting)

No v3 project on disk holds a native algorithmic reverb, so v3 sessions could not be given one.
`donors.retarget_version` derives a v3 record from a v5 one. The schema delta is exactly three
things, measured by diffing the library's own v3/v5 pairs:

| | v3 | v5 |
|---|---|---|
| payload `+0` schema constant | 464 | 424 |
| payload `+116` plugin-variant id | absent (0) | present |
| trailing bytes after the parameter chunk | *n* | *n* + 4 |

Downgrading reproduced every real v3 donor with **no unexplained structural bytes**. Two limits
are enforced:

- **Upgrading is refused.** v3→v5 would have to invent the plugin-variant id, which selects the
  mono/stereo build; a wrong one is worse than no donor.
- **A plugin whose float count changed between versions is refused.** Klopfgeist has 14 floats
  at v3 and 15 at v5 with no trailer, so its 4-byte delta is a *parameter*, not schema slack —
  dropping it would truncate the chunk while its count word still claimed the old length. The
  guard requires ≥4 bytes of trailer after the chunk.

It stays an inference for any plugin with no v3 counterpart to check against, so the run prints
a warning naming every derived donor and such a project must be opened in Logic before it is
trusted. Re-saving the session in Logic (which migrates it to v5) is the certain alternative.

### Two checks that run on every build

- **shape** — a strip-sourced chain must reproduce that strip's plugin order, so a config that
  silently omits a plugin the strip carries is caught.
- **values** — after the records are written, `verify_strip_values` reads the result back and
  compares every strip-sourced float to its strip. A mismatch aborts the write. Slot counts
  and structural validation can both pass on a project that carries a factory plugin, so
  success is measured by reading the artifact, not by the report.

A shorter source chunk than the donor holds (the guitar bus EQ on hand is 51 floats where the
drum strips are 52) is reported rather than silently written as a partial copy.

The run reports which references matched, which are configured but absent from this project,
and which wanted a plugin with no donor available, so a silent no-op is impossible.

## `project` — read-only `.logicx` analyzer

```bash
# inventory a whole song/template: per-channel chains, AU preset names, native params
bin/run logic project "/path/to/Song.logicx"
bin/run logic project "/path/to/Song.logicx" --json
```

Walks the channel-strip (`OCuA`) blocks inside `Alternatives/000/ProjectData` and prints,
per channel, the **insert chain** with **AU preset names**, **the parameters of Logic's own
plug-ins by their measured tables** (effects, instruments and MIDI effects alike; Channel EQ and
the Compressor by their own decoders), and the **`.cst` reference** (`⟨loads Kick In.cst⟩` — which saved
strip the channel loads; clean-save templates carry refs with no embedded state, so this IS
their wiring map), plus project metadata and the track-name table. Channels are labelled by
strip type — `Audio N`, `Aux N` (the bus chains — Logic's raw `Bus` objects carry no
inserts), `Inst`, `Input`, `Output`, `Master`. The metronome's Klopfgeist is no insert of the
user's and is left out: it sits on the instrument channel bound to the Environment's own
`Click` object, the `ivnE` named Click that no track row carries (76, bound to `Inst 2` in Logic's
new projects; `inserts-native-logic`). A Klopfgeist chosen on a track is listed
(`instrument-klopfgeist-logic-13-0-1`).

**Read-only.** The writing commands (`chains`, `levels --to`, `stacks --move`, `retrack`) work
on a copy under `--out`; every service validates its own result. Capability by layer:

| Layer | Read |
|---|---|
| Insert chain (plugin order) · AU preset names · track names · project metadata | ✅ |
| Logic's own plug-ins' parameter values (every measured table: effects, instruments, MIDI effects) | ✅ — but finished 3rd-party mixes use almost none |
| 3rd-party knob values (FabFilter / iZotope / Neural / Ampeg / …) | ✅ via `logicxkit au strip` (AU-host decode); here: preset *name* only. sonible/Waves partial — see `au` README |
| Sends / output bus / fader / pan | ✅ `logic manifest` — fader in dB and pan (`+116` u32, `+89`), output (tail UUID), sends with their level in dB, mode and bypass |

```bash
bin/run logic manifest "Song.logicx" [--json]        # tracks, stacks, channels from decoded fields
bin/run logic recdiff A B [--baseline X Y] [--json]  # positional record diff of two saves
```

## `arrangement` and `tempo` — the arrangement track and the tempo track

Both are sequence triples near the head of ProjectData whose `qSvE` payload is 16-byte
lines (`services/song/events.py`): a line whose byte 7 has its top bit clear starts an event
(type u32 at +0, tick u32 at +4; 960 ticks per quarter, bar 1 at tick 38400), a line whose
byte 7 has the top bit set continues the event before it (0x88 is the data line; 0xb4 carries a
tempo curve's four undecoded fields; 0xb1 is all zero on every save on hand, its meaning unknown), and type 0xf1 at tick
0x3fffffff ends the sequence.

**Arrangement** (`services/song/arrangement.py`): events of type 0x12, one per section. The data
line holds the slot of the section's `qSxT` text record at +0, the section kind at +8
(0 custom or intro, 1 verse, 2 chorus, 3 bridge, 4 outro) and the length in ticks at +12.
The text record's name is NUL-terminated UTF-8 at +98, or an RTF document whose text is the
name: the form Logic's own rename writes (a marker's in the Marker List, a section's through
Rename…), with `\'hh` for a cp1252 byte and `\uN` for a UTF-16 unit, two for a character past
the BMP (`services/song/rtf.py`). Logic showed a plain UTF-8 name written here and re-saved the
record byte for byte (`names-text-*`, 2026-10-02).
Every section of one song, with quarter-bar lengths, reproduced Logic's display exactly.

**Tempo** (`services/song/tempo.py`): `gnoS +110` is `bpm × 10000` — the tempo the LCD showed
when the song was saved — and +114 the tempo at bar 1 (+198 repeats it). Events of type
0x60 carry `bpm × 10000` at data +0; a head flag 0x40 marks a point Logic generated for a
ramp (one every 480 ticks); data +8 is the point's time in 1/2000 s from Logic's SMPTE origin
(01:00:00:00 = 7 200 000 at bar 1), which Logic's own list points and curve runs carry to the
digit. A step Logic draws from the tempo track is two events one tick
apart with 0xb4/0xb1 lines; one added from the Tempo List is a single bare event. Matched on
every song on hand, ramps and steps included. The 0xb4 line's four fields are
undecoded; the 0xb1 line is all zero on every save on hand — the bar-1 event of the owner's template-born songs carries
one, edited or not, a drawn curve one on a later event, the blank project's saves none (2026-11-13) — so it is not a curve
and its meaning is unknown. The event type is the u16 at +0: a change Logic added carried a nonzero word at +2.

Edits (`--out` required, on a copy): `arrangement --rename N=NAME`, `--move N=BAR`, `--length
N=BARS`, `--delete N` (the section and its text record; Logic 13.0's re-save of a delete that left the record dropped it,
2026-11-13), `--add BAR:BARS:NAME[:KIND]` (N as the listing numbers the sections), `tempo
--set BPM` (the bar-1 event, every `gnoS` word that held its old value, and every later point's time word, moved by the
change as 13.0's re-save of a set recomputed it, 2026-11-13, where the constant-tempo model fits the map's stored words
within a unit — every Logic-written map on hand; the drawn curve of `mix-04` sits far off it and keeps its words) and `tempo --add
BAR=BPM`. A renamed section's text record is rebuilt plain (`arrangement_write.py`); Logic's re-save
of a rename plus a resize kept both byte for byte (2026-09-06), a move plus a delete came back from
Logic's re-save event for event (2026-09-07), and `tempo --set 180` showed on Logic's LCD and
survived its re-save. `--add BAR:BARS:NAME[:KIND]` makes a section the way Logic's own add did: the
name record takes the lowest free multiple-of-4 slot among the `qSxT` records — their own slot
space, the registry is untouched — with the head Logic writes for a fresh one
(`section-text-12.3.1.json` under the data root, form word 0x14), sits in slot order among them, and
the event joins the sequence in tick order. Ours reproduced Logic's add record for record, and
Logic's re-save of a section and a tempo change we added kept both. `tempo --add BAR=BPM` writes
what Logic's own added change was: one bare 32-byte event — no curve lines — with the bpm word, `40
88` at +22 of the data line and the point's time word at +8, the same word Logic's Tempo List wrote
for its own point on the blank project (2026-09-14). The word at head +2 is 27511 (0x6b77) on the
three points the Tempo List added to the owner's song (bars 118, 111 and 103, 2026-09-16) and 0 on
the two it created on the blank, on ramp points and on bar 1 — so it is not the mark of a created
point; meaning unknown. Ours writes zero, which Logic accepted. Head +15 bit 0 is set once the list
edits a point; cleared by hand and re-saved, Logic left it cleared (2026-09-17), so it is edit
state, not something Logic reads back. `tempo --ramp BAR=BPM:BAR=BPM [--density N]` writes what
Logic's Tempo Operations "Create Tempo Curve" writes (linear, 1/8, continue with the new tempo): one
plain event per division from the start bar to the end bar, each holding the tempo at the middle of
its division, the last one the end tempo exactly, no curve lines. Logic's re-save of ours kept all
sixty-six events and rewrote only their time words, then still a guess. A curve drawn by hand on the
tempo track is the other shape — ramp points flagged 0x40 with a 0xb4 curve line on the first — and
is read only. Adding a section needs an index-table slot for its text record, and adding a tempo
change the 0xb4 curve line — both unmeasured, so neither is offered.

**Signature track and project settings** (`services/song/signature.py`, `settings.py`,
`signature_write.py`; `logic signature PROJECT [--out DIR --time N/D --key KEY --division N]`).
The first sequence triple is the signature track. Type 0x30 events are time signatures:
numerator at head +12, denominator's log2 at +11, the bar index as i16 at data +8 (bar 1 = 0,
negative before it) and bar 1's tick at data +12; the first one sits on the earliest bar line
before bar 1 (tick 0 for 4/4, 960 for 3/4). Type 0x32 events are key signatures: head +12 is 7
plus the number of sharps, with bit 0x10 set for a minor key (C major 7, G major 8, A minor
0x17, E minor 0x18); the song record's root at +179 is the key's own tonic (A minor 9). Bit 7 of
head +15 marks the event Logic last edited. In the song record, `gnoS +192` is the LCD's
division as the popup's index (/16 = 7, /32 = 9, /48 = 10), +480 the ticks per division, +179
the key's root in semitones above C; each repeats 700 bytes on. Measured 2026-09-06 on Logic's
own edits of a 5/4 song: 5/4 to 3/4 at bar 1 (Logic re-snapped a later 4/4 change to the next
bar line of the new meter, so `--time` refuses songs with later changes), C to G major, /32 to
/48; A minor and E minor (2026-09-07). `--key-at BAR=KEY` and `--time-at BAR=N/D` add changes
after bar 1 the way Logic's Signature List does: a key change is a bare 0x32 event with its own
tick at data +12, a meter change a 0x30 event with the bar index at data +8 and one empty
continuation line; Logic's re-save of ours kept all four events byte for byte. Logic's own
Signature List on the blank project (2026-09-14, `signature-meter-created-logic` …
`signature-key-a-minor-logic`): Create with the playhead at bar 5 beat 3 made a 5/4 on the next
bar line, bar 6, and with the type set to Key an F major at the playhead itself; a Tempo List
Create made a point at the playhead. Those events match ours byte for byte but for two words:
head +15 is 0x80 on the event just created and gains bit 0 once the list edits it (ours write
0x01), and data +12 holds the playhead's tick on a created meter change and 0 on a created key
change, where ours write the event's tick. A meter change made equal to its predecessor is
dropped by Logic on the next edit.

**Channel records past a session's count** (`services/mixer/channel_alloc.py`,
`services/arrange/inputs_create.py`, `services/arrange/addtrack_pattern.py`; `add-track` and
`apply-template` use them). A free `Audio N` strip is one of three kinds. A bare (201-byte) stub
that keeps its own UUID is one no track has used, and Logic's New Audio Track never binds one:
over eleven adds, 12.3.1 and 12.4, mono and stereo (`tracks-two-audio-logic`,
`tracks-three-audio-logic`, `tracks-four-audio-logic`, `tracks-stereo-pair-logic`,
`upgraded-three-audio-logic`, `stackid-s1-logic`, `gone-i2-logic`, `addtrack-lanes-after-logic`),
it inserted a fresh strip at the first such stub, so later adds follow earlier ones and the stubs
and the Preview strip, the last `Audio` strip of every save on hand, stay after them. A shaped
strip (240 bytes and more) is bound first (four adds, 2026-09-04), and so is a deleted track's
bare strip, its own UUID zeroed (`gone-d3-logic`); a stereo track binds the lowest free used
strip whatever its width and makes it stereo — Logic 12.4's stereo add took a deleted mono
track's bare strip (`gone-m2-logic`) and, on the owner's mix-04, the first free shaped mono
strip, Audio 7 (`mix-04-12-4-newtrack-logic`), each with a new UUID and the stereo bit set. A
fresh 201-byte channel
(`audio-channel-12.3.1.json` under the data root) goes at the first never-used stub, else before
the Preview strip, numbered by position; the `Audio` strips behind it are renumbered, every later
channel owner and every object bound above it moves up one, and the count record gains one Audio.
`add-track` reproduces the strips of each of those adds whose before save is on hand
(`test_addtrack_strips.py`), and Logic's re-save kept fresh channels it wrote byte for byte. An `Input N`
past the count is the same insert after the last mono input, copied from one with its own UUID
and the count record's input word (+30) bumped; six made on a 20-input legacy song survived
Logic's re-save with their routing intact. Sends address buses as `bus + device inputs - 1`,
where the device input count is the count record's +36 word, which Logic keeps at the project's
original value — not the number of `Input` records (`sends.device_inputs`).

**Nudge value is not project data.** The toolbar's Nudge Value popup lives in Logic's own
preferences (`com.apple.logic10`, key `NudgeIncrement`), flushed when Logic quits. Five
saves of one project that differed only in the popup left ProjectData, `DisplayState.plist`
and `DisplayStateArchive` unchanged beyond save churn (2026-09-06). Measured numbers: Tick 0,
Bar 3, Sample 6 (the rest of the popup unmeasured). Nothing here reads or writes it;
`defaults read com.apple.logic10 NudgeIncrement` does, once Logic has quit.

## `modes` — the transport modes and the count-in

What the control bar shows lit lives in the `gnoS` song record (payload offsets; each byte
repeats 700 on and Logic moves both copies): +187 Replace, +188 Solo, +194 Cycle, +195
Autopunch, one byte each with 1 = on; +224 bit 0 Metronome Click; +137 bit 4 Use Musical
Grid; +240 the count-in length as the Record menu orders it — 0 off, 1-6 that many bars,
7-15 one to nine beats (the Count In button turns 0 into 1 Bar). Pinned on Logic 12.3.1 saves
of one project with one press each (2026-09-08); our write of two presses over the base
matched Logic's save of the same presses but for three bytes Logic churns on any press
(record offsets 173, 258, 2504). **Confirmed 2026-09-08:** a copy with Cycle, Metronome Click,
Use Musical Grid and a 3/4 count-in written by `logic modes` came up in Logic with those lit
and was re-saved with every one intact; Solo alone came back off — Logic clears it on load,
so `copy_modes` leaves it out. Software Monitoring, Auto Input Monitoring, Pre Fader
Metering, Low Latency Monitoring and Allow Quick Punch-In left the project untouched — they
are Logic's own settings (`prefs`). Skip Cycle is the two cycle locators swapped, not a flag.

`logic modes PROJECT` reads them; `--out DIR --set Cycle=on --set 'Count-in=2 Bars'` writes
a copy, `--from OTHER` copies another project's set. `apply-template` copies the template's
after the display state (`--skip modes` leaves them).

## `metronome` — the Metronome and Recording project settings

**The project's settings on 13.0.1** (2026-12-28, `test_settings_patterns.py`): sixteen saves of one project, each after a pattern
of its settings was pressed, a row on in the patterns its number codes, the fourteenth on 2026-12-29. 143 rows read as they were
left on screen; the rows a save did not follow are in its `not_followed`. The display mode was
chosen in a save of its own (2026-12-30, `controlbar-display-large-13-0-1-logic`: Beats & Project (Large), mode 4). 13.0.1's Customize list has a Browser row, which moves the
file's `Library` box, and no Library or Apple Loops row.

The two panes of File > Project Settings that a tracking template carries. In the `gnoS` song record
(payload offsets): +224 is the click byte — bit 0 Click while playing (the bar's Metronome button,
which also flips bit 2 of +2468), bit 1 set = Click while recording *off*, bit 3 Simple mode, bit 7
set = Polyphonic clicks *off*; +223 bit 1 Automatically colorize takes (Logic 12; 13.0.1 keeps the
box in its own settings and leaves this bit as it was, `settings-p05-13-0-1-logic`, so nothing here reads or writes it); +227 bit 1 Automatically
erase duplicates, bit 5 Allow tempo change recording, bit 6 set = MIDI data reduction *off*; +284
the Pre-roll/Count-in radio (1 = pre-roll); +122 a u32 pre-roll time in 1/10000 s; the count-in
length is `modes`' +240. The Audio Click (Klopfgeist) rows are four 32-byte blocks from +516 — Bar,
Beat, Group, Division — velocity at +11 and note at +12 of each. The MIDI click rows are in the
Environment's click object, the one `ivnE` of 414 bytes whose payload opens 0xe8 0x03: four 48-byte
rows from +180 — Bar, Beat, Division, Group — note-on status (0x90 + channel - 1) at +6, bit 7 of
+13 set when the row is off, velocity at +17, note at +18. Only the +224 byte has its copy 700 on
kept in step by Logic; the rest of this block's copy is stale and left alone. Pinned on Logic 12.3.1
saves of one change each (2026-09-08); our write of each box over the save before it matched Logic's
save of it but for the churn bytes. **Confirmed 2026-09-08:** a copy with six boxes and a 2 s
pre-roll written by `logic metronome`, and one with another save's rows copied in, each opened in
Logic showing the pane as written and were re-saved intact. Not carried: "Only during count-in"
(disabled while measuring), the Klopfgeist on/off box (wrote nothing), and the click's output and
Klopfgeist tone, which are the click channel's own plugin state.

`logic metronome PROJECT` reads it all; `--out DIR --set 'Simple mode=on' --set 'Pre-roll
seconds=2'` writes a copy, `--from OTHER` copies the panes whole. `apply-template` copies the
template's after the modes (`--skip metronome` leaves them).

The pane's Volume slider is the Click channel's fader (`OCuA` owner of the `Inst … Click`
channel, the same two fader bytes `levels` reads: 127 → 120 → 121 followed the slider on a blank
project, 2026-09-12); its Tone slider writes three bytes at +248 of that channel's key-2 record,
the Klopfgeist instrument's own state — located, not decoded. The Bar / Group / Beat / Division
row boxes are shared by the Klopfgeist and MIDI click sections: a row that is off greys both.

## `diff` — project↔project and project↔strip-library drift

```bash
# what changed between two projects (chains per channel label + metadata)
bin/run logic diff "A.logicx" "B.logicx"

# does each channel still match the saved .cst it references? (the Snare Down catch)
bin/run logic diff "Song.logicx" --library            # default: Channel Strip Settings
bin/run logic diff "Song.logicx" --library "/path"    # custom library root
```

`--library` with no path falls back to `LOGICXKIT_STRIP_ROOT`, else to Logic's own
`~/Music/Audio Music Apps/Channel Strip Settings`.

Exit 0 = identical / all match, 1 = differences or drift. Library mode compares **plugin
sequences** (preset names ignored) for channels that embed a chain; statuses `match` /
`drift` / `missing`. Drift is normal on a mature template: a saved bus strip often holds an
older chain than the project that references it. Name collisions resolve to the first sorted
path (check `path` in `--json`).

## `image` — extract the auto-saved window screenshot

```bash
bin/run logic image "Song.logicx" [-o out.jpg]
```

Copies `Alternatives/<first>/WindowImage.jpg` out of the bundle — Logic saves one
automatically on every save. **It shows whatever view was open at save** (often partial);
levels/sends/routing are recoverable only visually, so a save made with the full mixer
zoomed out turns this into a free whole-board reference.

## `ocr` — read the WindowImage programmatically

```bash
bin/run logic ocr "Song.logicx"        # fader row + text-item count
bin/run logic ocr mixer.jpg --json     # every token with normalized positions
```

Apple Vision OCR (`src/logicxkit/native/vision_ocr.swift`, compiled and run on demand by the
`swift` toolchain — this, like the rest of the module, is macOS-only and wants Logic Pro
installed) reads Logic's UI text essentially verbatim — validated digit-for-digit against the
hand-read fader table for the Recording template. The default view extracts the **fader row**
(the dominant horizontal band of dB-looking tokens, left→right); pairing values with channel
names is deliberately left manual, since the image shows whatever view was open at save. This
closes most of the "levels are visual-only" gap.

## `neural` — decode Neural DSP knob values

```bash
bin/run logic neural "/path/to/Guitar SLO.cst"          # every Neural instance + params
bin/run logic neural "/path/to/Song.logicx" --json      # whole project, structured
```

The one third party whose state is machine-readable. Logic embeds 3rd-party AU state
as an XML plist (identically in `.cst` and `.logicx` `ProjectData`); for JUCE plugins
the `jucePluginState` key holds the state, and Neural DSP ships two decodable
generations of it:

| Format | Found in | Shape |
|---|---|---|
| **`VC2!` XML container** | current X-edition plugins (SLO X, Nolly, Gojira X) | `<appModel>` XML — every knob a named attribute, grouped by section (`amp`, `soldanoEQ`, pedals, cab mics) |
| **binary ValueTree** | the original Soldano SLO-100 | `PARAM` id/value (float64) children + `presetNameProp` / `plugin_name` props |

Neural instances are identified by AU manufacturer fourcc `NDSP`; in a `.logicx` each
state is attributed to its mixer channel (`Audio N`). Amp knobs are normalized 0–1
(0.5 = noon); gate thresholds / delay times / mic levels are real units. Read-only —
writing 3rd-party state back is out of scope by design.

## Recommended workflow for a new set

1. In Logic, build **one** strip by hand with the exact plugin chain you want
   (e.g. Channel EQ → Compressor). Save it as a `.cst`.
2. `decode --json` that strip to get a starting spec entry.
3. Duplicate the entry per source, edit the numbers, point `template` at your
   hand-built `.cst` and `output_dir` at a new folder.
4. `verify`, then `build`.

## Spec format

Every path a spec names resolves the same way: absolute (or `~`-prefixed) wins; otherwise it
hangs off a root, and never off the process's working directory. `services/mixer/library.py` is the
one resolver, shared with chain configs (`strip_root` + `strip`).

Which root depends on what is being written, because Logic keeps `Channel Strip Settings` and
`Plug-In Settings` as **siblings** under `~/Music/Audio Music Apps`:

| Spec paths | Root | Override |
|---|---|---|
| `.cst`: `template`, `output_dir`, `graft`/`reslot` donors, a chain's `strip`/`cst` | the strip library | spec's `strip_root`, else `LOGICXKIT_STRIP_ROOT` |
| `.pst`: a pst spec's `output_dir` | Logic's user folder | spec's `output_root`, else `LOGICXKIT_AUDIO_MUSIC_APPS` |

```jsonc
{
  "strip_root": "~/Music/Audio Music Apps/Channel Strip Settings",  // optional root for the relative paths below
  "template":   "Track/Lib/template.cst",      // global default chain (optional if every preset sets its own)
  "output_dir": "Track/Lib/output",            // .cst files written here
  "presets": {
    "Strip Name": {
      "template": "Track/Lib/other.cst",        // optional — overrides the global template for THIS strip
                                                 //   (use one template per chain shape: EQ-only / EQ+Comp / EQ+Env+Comp)
      "eq": {
        "hpf":        {"freq": 30},                          // filter: freq (+ optional slope)
        "peak1":      {"freq": 65, "gain": 3.0, "q": 1.0},   // peak/shelf: freq, gain, q
        "high_shelf": {"freq": 10000, "gain": 2.0, "q": 0.71}
        // omitted bands stay flat/off; optional "master_gain"
      },
      "comp": {
        "circuit": "StudioFET", "threshold": -20, "ratio": 3,
        "attack": 15, "release": 75, "gain": 4, "knee": 0.5
        // optional: peak_rms (0=peak,1=rms), auto_gain, auto_release, limiter…
      }
    }
  }
}
```

Both `eq` and `comp` are optional per preset — omit one to leave that plugin as
the template has it.

## Caveat on thresholds

Compressor thresholds are absolute dB and depend on your incoming track levels.
Treat a spec's thresholds as starting points and nudge ±4 dB
once you hear real takes.

**Making the track** (Logic's own first section on a song without one, 2026-09-13): after the
last `tSxT` Logic inserts the section sequence triple (`qeSM` 341, `karT` 36, `qSvE` with the
section event), a second triple with an empty `qSvE`, and a `snrT` (504 bytes); it replaces the
68-byte `OgnS` before the first `rpyH` with a 774-byte one, appends a 734-byte `MneG` (a bplist)
and two `qSxT` — an empty text at slot 0, the section's name at slot 4. `arrangement --add`
writes the same from `arrangement-track-12.3.1.json`, and Logic re-saved one with the section
intact. A Logic 12.4 save can already carry the pair with both `qSvE` empty and no `snrT` after
them (a live set, 2026-10-25); `--add` then writes into that section sequence — a second pair
inserted before it left Logic's arrangement track empty. Sections need not touch: Logic 12.4
showed a set's written one per song with the gaps between songs unclaimed, and its re-save kept
every start and length (`arrangement-gaps-resave`). The time signature line (`0x30`) carries the denominator's log2 at `+11` and the
numerator at `+12`; the key line (`0x32`) the key's index in the circle of fifths at `+12`
(C major 7) — read since 2026-09-06, the field offsets confirmed on the blank project's meter
edits.

