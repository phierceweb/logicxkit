# Changelog

Notable changes to logicxkit. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [semantic versioning](https://semver.org/spec/v2.0.0.html).

## 0.23.0 — 2026-12-30

### Added

- `takes PROJECT --play TRACK=LANE (--out DIR | --plan)`, repeatable, writes a copy where that lane of the track's take
  folder, a take or a comp, is the one that plays.
- `takes PROJECT --unpack [--track NAME] [--all-sound] (--out DIR | --plan)` writes a copy where each lane of a take folder is
  on a track of its own: the lane that plays stays, each other one goes to a new track under it, its regions muted unless
  `--all-sound` is given. When the folder's track is switched off or hidden, so is a new track.
- `levels PROJECT --ride CHANNEL=DB --out DIR`, repeatable, turns a channel's Volume automation up or down as a whole by a
  number of dB.

### Changed

- `levels` marks each channel whose fader its Volume automation sets, with the lowest and highest level the automation holds
  (`volume_automation` in `--json`), and lists it at 0 dB too. `--fader` and `--to` name each channel they change where the
  automation plays over the fader.
- Between two points of different values `automation --set` writes points like those Logic draws a slope with, on Volume,
  ±Volume, Pan and plug-in parameters, and the report says how many (`N point(s) between`). Mute, Solo and the plug-in
  parameters whose table calls them a switch or a list of choices hold a value until the next point, and so does one that
  takes `on` and `off`, with every value typed so. **Earlier versions wrote the points alone.** To hold one on a lane that
  slopes, give it again just before the change: `90@1,90@4.99,60@5`.
- `automation` marks the points Logic, or `--set`, wrote between two others `(ramp point)`, counts them, and has `ramp` in
  `--json`. `replace-plugin` keeps the mark on the lanes it carries.
- `regions` says when an audio region's fade-out slows down, when a Solo silences it and when its SMPTE position is locked, and
  gives a MIDI region's Velocity Offset, Dynamics and Gate Time; `--json` has them on every region (`out_slow_down` in `fade`,
  `solo_silenced`, `smpte_locked`, and `params` on a MIDI region).
- `midi` marks a muted note `(muted)`, and `automation` a curve that is switched off `curve off` (`muted` and `curve_off` in
  `--json`).
- `automation --set` tells a number given to a switch of Logic's own plug-ins that it takes `on` or `off`.

### Removed

- `metronome` no longer lists, sets or copies Automatically colorize takes, and `apply-template` and `migrate` leave it as the
  project has it: Logic 13 keeps that box in its own settings.

### Fixed

- `automation` lists a plug-in parameter numbered past 255 by its own number, where it took it for another
  parameter, and setting or clearing that other one leaves its lane alone. `--set` refuses a number past 255. With
  `--keep-automation`, `replace-plugin` writes no copy for a slot with such a lane, and `swap-plugin` leaves the slot as it is
  and exits 1; both wrote the lane back on the wrong parameter.
- `regions` reads and writes a region's gain in dB as Logic does. **Earlier versions listed ten times the gain a region
  has, and `--gain` wrote a tenth of the one asked for**: `--gain 2=5` made +0.5 dB. A copy made with one keeps the small
  gain, now lists it as it is, and needs its gain set again. `--gain` takes a gain from -30 to 30 dB in steps
  of 0.1, or the one the region already has, and refuses any other with no copy written; the listing and
  `--json` give that gain back, and an edit of another parameter leaves it as it is.
- `regions` and `midi` list a region's and an event's bar in the song's own time signatures, where they counted every bar
  as 4/4: a listed bar from bar 1 on, typed back into `regions --move` or `--split`, is the listed place, to
  the two decimals the listing prints.
- `width`, `chains`, `apply-template` and `migrate` number the bus that feeds an aux as Logic does for the width they give
  the aux, where they kept the number of the old width. Logic corrects the number in an earlier copy when it saves it.
- `send --add`, `route --output`, `apply-template` and `migrate` leave the new aux strip they make for an unused bus at
  0 dB, as Logic does. **Earlier versions left it fully down**, where the project had no spare aux strip, so what the bus
  carries is silent in that copy until the aux's fader is raised.

## 0.22.0 — 2026-12-24

### Added

- `migrate --track NAME` and `--stack NAME`, each repeatable, keep the run to the named tracks of the song and the
  tracks in the named stacks. A name the song has no track or stack for is refused and no copy is
  written; where the run says that nothing changed on the named tracks, none is either.
- `takes PROJECT [--track NAME] [--json]` lists the take folders: each one's lanes, the audio on each, the lane that
  plays, and the lane each piece of a comp is from. `regions` shows a take folder as one line, and in `--json` under
  `take_folders`.
- `takes PROJECT --flatten [--track NAME] (--out DIR | --plan)` writes a copy where the lane of a take folder that plays, a
  take or a comp, is ordinary regions on its track and the folder is gone.
- `add-track PROJECT --duplicate TRACK [--name NAME] (--out DIR | --plan)` writes a copy with a double of an audio or
  instrument track under it: its plug-ins, sends, levels, routing, color, icon, stack and group, without its regions and
  automation.
- `files PROJECT [--unplayed] [--missing] [--json]` lists the project's audio files with what plays each one in every
  alternative: those a region plays, those only a take folder, a hidden track alternative or Smart Tempo uses, those
  nothing uses, those that are not on disk, and those in its audio folders it does not name.
- `files PROJECT --clean [--unlisted] (--out DIR | --plan)` writes a copy without the audio files nothing uses, their
  records and the project backups; `--unlisted` leaves out the files the project does not name too.

### Changed

- `apply-template` and `migrate` clear a strip reference the template's channel lacks where the run replaces that
  channel's chain.
- The notice a write not yet confirmed in Logic prints is not printed with `--plan`.
- `regions --move`, `--to-track` and `--audio`, and `split-sections --to`, refuse a track that holds a take folder,
  naming its bar.
- `strip-save` and `patch --build` are confirmed from a Logic 13 save: Logic 13.0.1 loaded the strip and the patch from
  the library with every insert.
- The slider positions a written value lands on, the output strip's rows and the stereo rows read the same from
  Logic 13.0.1's saves of the projects that measured them.
- `strip-silence`, `split-sections`, `songs`, `drums-to-midi` and `quantize-drums` refuse a track that holds a take
  folder and no audio region of its own, naming it.
- Requires `groovebin~=0.17.0`.

### Fixed

- `apply-template --track` and `--stack`: a named track whose neighbour in the template is not named is moved once;
  inputs are made only up to those the named tracks take; a stack with no tracks in it changes
  nothing; a named track that the template keeps in a stack the song does not have is not taken out of its own.
- Two tracks that share a name are told apart. `strip-silence`, `split-sections` and `songs`, `midi --track` with an
  edit, and the `regions` and `midi` listings take `NAME (STRIP)`, as in `Guitar (Audio 5)`, and work on that track
  alone. `strip-silence` and `songs` refuse a name two tracks share instead of working on both, and so does a `midi`
  edit when both hold MIDI; the message lists the choices.
- `strip-silence`, `songs`, `quantize-drums` and `drums-to-midi` read the recording a region plays when its file has
  another name than the region, as a comp's does.
- `regions` marks a region's colour as differing from its track's by the track it is on, not by another of that name.
- A third send that moves a project's plug-in slots from key 2 to key 4 (`send`, `apply-template`, `migrate`) also sets
  the channel-count record's copy of that key.
- `migrate --verify` runs with Logic closed at the start when the audio interface it last used is not connected.

## 0.21.0 — 2026-12-21

### Added

- `settings` lists an iZotope plug-in's modules that are on, in its own order, under the state's own names
  (Nectar 4, Neutron 5 Transient Shaper, Ozone 11 and the rest), read from the project file; for Neutron 5, Nectar 4
  and Ozone 11, the modules their maps do not read. A state that keeps no chain has every part that holds a setting listed, in the
  state's order, meters and analysers included.
- `au strip` reads an iZotope state from the file when the AU host does not (`--no-host`, the plug-in not
  installed): its modules, and in `--json` its chain and every parameter.
- A limiter family: `settings` reads TR5 Stealth Limiter's and Ozone 11's Maximizer's gain and ceiling and
  Logic's Limiter's gain, ceiling, release and lookahead, `settings --set` sets the Limiter's, and
  `replace-plugin --translate` and `tracking-chains` make the first two a Limiter.
  TR5 Stealth Limiter and Ozone 11's Maximizer cross into Logic's Limiter as its Gain and Output Level, each
  set to the nearest 0.1 dB within the Limiter's range; the Limiter keeps its own Release and Lookahead, and
  every other Ozone 11 module that is on is named as not carried.
- `au strip` reads TR5 Stealth Limiter's current snapshot from the file, ahead of the AU host.
- Nectar 4 crosses into Logic's own Channel EQ and Compressor: `settings` reads its two EQs and its compressor.
  A Nectar 4 EQ's mix under 100 % is reported when it crosses into a Channel EQ, its bands carried at full strength.
- When `replace-plugin --translate` or `tracking-chains` makes Logic's own from a Neutron 5 or a Nectar 4 whose
  state keeps a chain, its modules that are on and that none of those plug-ins carries are named as not carried.

### Changed

- `--translate` of a compressor with auto gain on into Logic's Compressor reports it against the Compressor's
  own Auto Gain (Off, 0 dB, -12 dB) instead of as having no analogue; so does a dropped auto gain lane.
- `tracking-chains` makes a Neutron 5's plug-ins in the order its own chain runs them.
  A plug-in carrying several families becomes one of Logic's own per module that is on — not switched off,
  and in the plug-in's chain when its state keeps one — made in the order its chain runs them, or eq, gate,
  compressor, multiband when its state keeps no chain.
- On a compressor's, gate's or limiter's line, `settings` prints a value that is zero but for a float's residue as 0.
- A console traceback leaves out local variables; `LOG_TRACEBACK_LOCALS=1` shows them (pw-foundation 1.1).
- Requires `pw-foundation~=1.1` and `groovebin~=0.14.0`.

## 0.20.0 — 2026-12-17

### Changed

- `--help` says what every argument of every command is.
- Every `logic` command refuses a project whose `ProjectData` is cut short or is not a Logic project file;
  the readers used to print what they found. One such project in a folder given to `plugins` refuses the
  whole run, by name.
- Most `logic` reads of a project saved before Logic 11.2 say so on stderr, naming the alternative;
  `LOGICXKIT_NO_NOTICE=1` silences the line.

### Fixed

- `logic midi --help` prints the `--swing` line as written.
- `logic patch` expands a quoted `~`.
- A write that is refused, or stopped by an error or Ctrl-C while it makes or edits its copy, no longer
  removes a folder of the project's name that was already under `--out`. A killed one can leave that folder
  hidden beside its unfinished copy.
- A `chains` or `swap-plugin` run that changes nothing and exits 1 no longer replaces a folder of the project's
  name that was already under `--out`.
- `retrack --map` no longer leaves a hidden partial copy when it fails.
- A song folder given as `.`, or a project by its file name from inside its folder, is copied beside what
  `--out` holds; the run used to delete all of that and fail.
- An edit of a project given through a symbolic link no longer lands in the original.
- An `--out` where the copy would go over the project is refused in other capitals too; the copy used to
  replace the project.
- A write whose copy would go over another project it reads is refused; that project used to be deleted.

## 0.19.0 — 2026-12-14

### Added

- `swap-plugin` and `replace-plugin --translate` write a Pro-C 3's whole state from the Pro-C 2 it replaces.
- Pro-C 3 is a compressor to `settings` and `--set`, to `--translate` and `swap-plugin`, to `tracking-chains`
  and to `chains --verify`.
- `logic midi` and `logic regions` list the Drummer regions Logic 13 generates and `midi --export` writes
  their notes; an edit of one is refused.
- `--plan` on `retrack`, `add-plugin`, `remove-plugin`, `replace-plugin`, `transplant`, `bypass`,
  `clear-slots`, `route`, `send`, `strip-save`, `reorder`, `colour`, `rename`, `hide`, `add-track`,
  `stack-create` and `migrate`: the edit is run in memory and reported, and nothing is written; `--out` is
  not needed with it.

### Changed

- Requires `groovebin~=0.10.0`.
- On a project with a saved strip or loaded patch at the reference's key and no MIDI effect, a chain grown
  by `add-plugin`, `chains` or `transplant` moves the slot key range up one key for each slot more the
  mixer then shows.
- `add-plugin` leaves a mono audio channel that holds only mono effects of Logic's own reading stereo once it puts a
  Rotor Cabinet or EVOC 20 Filterbank after them, as Logic's slot menu does, and refuses one ahead of such an
  effect; an effect of Logic's own with a mono build that it then adds ahead of that plug-in goes in mono.
- A Fuzz-Wah or Spectral Gate that `add-plugin` or `replace-plugin` puts on a mono audio channel holding only mono
  effects of Logic's own goes in mono, as Logic's slot menu inserts it, and the channel reads mono still.

### Fixed

- `replace-plugin`, `swap-plugin` and `tracking-chains` leave every other plug-in on the channel in the slot
  it was in when the slot after the replaced one is empty.
- `replace-plugin` replaces a mono channel's one Fuzz-Wah, Spectral Gate or Rotor Cabinet with another of the three.
- `remove-plugin` and `replace-plugin` take out the Fuzz-Wah, Spectral Gate, Rotor Cabinet or EVOC 20 Filterbank
  that is last on a mono audio channel reading stereo with only Logic's mono effects ahead of it, or put an effect of
  Logic's own with a mono build in its place, and the channel reads mono again.

## 0.18.0 — 2026-11-29

### Changed

- Requires `groovebin~=0.9.0`. In `logic midi`'s transforms a note value takes a dot (`1/8.`, one and a
  half times the note), `--quantize length=` leaves no note shorter than one grid, and a number takes
  ASCII digits only.
- `remove-plugin` and `clear-slots` bring the slot key range down as Logic's save does when a removal
  leaves the mixer fewer slots to show — the shown-slot count and the reference's place — except on the
  projects `docs/commands.md` says keep their range.
- On a project with no saved strip or loaded patch at the reference's key, `add-plugin`, `chains` and
  `transplant` no longer set the slot key range a grown chain needs from the project's distance from its highest
  slot key. On any project the mixer shows fifteen slots at most once they have written a slot, and all three
  refuse a slot past the fifteenth audio effect slot.
- `send --remove` lowers the slot base when the sends that raised it are gone and the sends left skip no
  key, as Logic 13.0's save does: every slot and property key, the channel records' base word and the
  count record's copy. On a Logic 12 save too, confirmed by Logic 13.0 opening and re-saving the write,
  not by Logic 12. A base lowered from 4 to 3 is not confirmed in Logic.
- `width` makes an audio track's input follow its width, as Logic's channel-mode button does: a track
  made stereo over `Input N` takes the pair that starts there, one made mono over a pair its first
  input; where the project holds no such input the track is left with none.
- `signature --time` at bar 1 writes the meter the song record shows, on a song with the one meter.
- A write that selects a row (`add-track`, `reorder`, `stack-create`, `stacks --move`, `--move-out` and
  `--flatten`, `apply-template`, `migrate`) sets the song record's two opening-selection words to that row,
  as Logic's re-save of the write holds them.

### Added

- `remove-plugin`, `replace-plugin`, `swap-plugin`, `clear-slots`, `tracking-chains` and `width` take
  Logic 13.0 saves (format 2514): each write on a 13.0 save re-saved by Logic 13.0 with its content as
  written, a cleared channel's Smart Controls archives regenerated, one byte of a new Compressor's slot set,
  and the Klopfgeist channel's `+80` byte every 13.0 re-save sets.

### Fixed

- `transplant` onto an `Inst` channel keeps its instrument: a chain with no instrument goes in from slot 2.
- `add-plugin`, `chains` and `transplant` refuse a slot that would reach one of the channel's MIDI effects where
  that MIDI effect does not move with the reference, instead of writing over or dropping it.
- The tests an sdist carries pass when run from the unpacked sdist, with no corpus and no checkout
  beside them; CI runs them there.

## 0.17.0 — 2026-11-13

### Added

- `regions` writes onto Logic 13.0 saves (format 2514): the edits, the MIDI edits, the parameters
  and `--audio`, each re-saved by Logic 13.0 with its content as written.
- `regions --audio`, `midi --region`, `beats` and `drums-to-midi` flag the track's arrange row as holding a
  region, as Logic does on its next save; `regions --audio` on a Logic 13.0 save writes the file record's
  13.0 leading word.
- A selected instrument, aux or stack-header row carries the flag Logic gives it, never an audio
  track's row; a new mixer-order row carries a track's 0x14; a selection move leaves every row's
  content mark where it was.
- `send --add`, `stack-create`, `add-track` and `arrangement --add` give the object they create the
  type word of the project's own Logic; on a 13.0 save that is 13.0's, where the 12.x template's stood.
- Logic 13.0's re-saves of the public writer saves and the stock plug-in saves, staged beside Logic
  12.3.1's and 12.4's as `<key>-13-0` twins; each reads as its source through every reader.
- The one-write commands take Logic 13.0 saves too: `rename`, `colour`, `hide`, `levels`, `route`,
  `send`, `bypass`, `add-plugin`, `add-track`, `reorder`, `group`, `markers`, `arrangement`, `tempo`,
  `signature`, `metronome`, `stack-create`, `stacks --move`, `midi`, `automation` and `beats`, each
  write on a 13.0 save re-saved by Logic 13.0 with its content as written.
- So do `transplant`, `chains`, `retrack`, `apply-template`, `migrate`, `header`, `controlbar`, `toolbar`,
  `modes`, `settings --set`, `quantize-drums`, `strip-silence`, `songs`, `split-sections` and `drums-to-midi`,
  each write on a 13.0 save re-saved by Logic 13.0 with its content as written; Logic 13.0's re-saves of the
  takes they ran on and of the library-setting save are staged. `remove-plugin`, `replace-plugin`,
  `swap-plugin`, `clear-slots`, `width` and `tracking-chains` still take 12.3.1's format only.
- The opened commands' other operations are measured on Logic 13.0 saves too — `stacks --flatten`, `--convert` and
  `--move-out`, `automation --copy` and `--clear`, `send --set`, `--remove` and `--add` with a level, `midi`'s region,
  note, transform, copy and delete writes, `add-track --instrument` and `--stereo`, the marker and section edits and
  `arrangement --fill`, `tempo --set` and `--ramp`, `signature --division`, `--key-at` and `--time-at`, the group
  edits, `route --output`, `bypass --enable`, `add-plugin` mid-chain, `--stack` and `--set`, `transplant --bypass`,
  `retrack --map`, `levels --to`, the display and metronome copies `--from` — each re-saved by Logic 13.0 with its content as written (`send --remove` re-laid by Logic); the saves are staged.
- A chain written past the shown slots (`add-plugin`, `chains`, `transplant`, `apply-template`) copies the
  shown-slot word into the channel-count record, and `regions --to-track` (so `split-sections --to`) flags
  the destination row as holding a region, as Logic's own save does.
- `send --add` writes the send record's class word of the project's own Logic (68 on a 13.0 save, 72 on 12.x);
  `arrangement --delete` drops the deleted section's text record; `tempo --set` moves the later tempo points' time
  words where the constant-tempo model fits the map's words (a drawn curve keeps them); `group --name` and `--setting`
  order a member's fader events Solo, Pan, Mute, Volume, the one order Logic's saves fit. A fresh write of each matches
  Logic 13.0's re-save of it, `send --add` but for the UUIDs it mints.

### Fixed

- `metronome` reads the MIDI click rows of a Logic 13.0 save.
- The sdist's tests collect on their own: a `chains --verify` test imported a module of the goldens tier, which
  the sdist leaves out.

## 0.16.0 — 2026-11-06

### Changed

- A command's capability row names the file formats it writes (`formats`); every row names 2513
  alone, so every writer still refuses a project another Logic saved. The refusal names the
  formats the command is measured on. `logic capabilities` and `docs/EVIDENCE.md` name any other
  format a command writes.
- `swap-plugin`'s dropped-lanes and side-chain notes name `--no-translate`, its own flag; neither note
  names a flag when translation ran.
- `chains --verify` reads a third-party slot through the headless AU host, every parameter against the
  file's state, for Pro-C 2's pairs and Pro-Q 4's blob where the plug-in is installed; another state, or
  one whose bytes do not parse, is reported as not compared.
- `apply-template` sends an output to a bus the template returns and the session will not: the bus is put in
  use first, the lowest free aux fed from it, as `route` does.
- A writer's refusal of a Logic 13.0 save names it ("saved by Logic 13.0", format 2514); the readers find a
  13.0 save's channel objects (type word 1312) and read its rows, stacks, channels, chains, sends, automation,
  regions, groups, tempo, markers and strip references as they read 12.4's.
- `regions --split` cuts a region crossfaded at its start: the parent keeps its crossfade, the piece carries
  none and takes the edited and selected bits, the partner is untouched, as Logic's own split does. One
  crossfaded at its end is still refused.
- `settings --set` writes a one-sided range's word end by name (`Dry=Mute`, `Lfo1 Cycles=inf`, `Stereo=mono`),
  reads it back as the word, and refuses a number past it: the 28 ends' floats are measured.
- Step FX's Step Mod 2 Hold and eleven more Space Designer parameters (its length, offset, size and volume envelope
  rows) carry their measured ranges.
- A skipped audio file reads as such in the library (`audio_regions.file_present`): the byte after the `LFUA`
  magic.
- `stacks --flatten` on a stack inside another gives the freed members the flattened header's own parent
  (the outer summing stack's header, none under a folder) and leaves every one of them selected, as
  Logic's Flatten Stack does.
- `add-track` after a track two levels down (inside a folder in a summing stack) puts the new track at the
  top level after the outer stack, as Logic's New Track does; a top-level row asked for from inside a stack
  lands after that stack.
- `stacks --convert` writes four folders it refused: one carrying a Mute lane (carried onto the reused aux's
  track), one whose reused aux has a lane of its own (dropped for the folder's, the pan or fader left at the
  dropped Pan or Volume lane's bar-1 point, as Logic does; a Solo lane, a Mute lane beside a Volume lane, or a
  Mute lane over an aux with lanes, is still refused), one with an
  insert on its strip (left there, out of use) and one whose bus a send feeds from outside (the aux is still
  reused); a folder holding its bus's own aux track gets a new aux as the header, the aux alone moved to the
  new bus. `stack-create --summing` keeps a member on the bus of an aux that is a member too.
- `stack-create` reuses a `Sub` strip out of use that carries a pan, an insert or a send, as Logic does:
  the pan kept, the inserts and sends dropped; a soloed one is still refused.

### Fixed

- `--set` refuses one row named twice, whatever the spelling (`Make Up` and `make_up`).
- `strip-silence --band` or `--ref` without the Swift toolchain is refused naming the audio file.
- `swap-plugin` exits 1 when it leaves a slot as it is, with `--plan` too.
- `chains`, `transplant` and every other write that places plug-in slots raise the mixer's shown-slot count to
  the longest chain plus one, as Logic's save does, so `settings`, `automation slot N` and `remove-plugin`
  reach slot 4 and up on the copy.
- `regions` and every reader of the song container read past an entry longer than 80 bytes, as in Logic's
  save of a project converted from an older Logic; a write that changes a container holding one, or that
  leaves an entry so, is refused.
- `chains` and `transplant` move the `.cst` reference and the Smart Controls archives up when a chain grows
  past the input's key headroom, as `add-plugin` does.
- A plug-in added on an instrument channel sets the mixer's shown-slot count from the audio effects alone,
  the instrument aside, and leaves the channel's MIDI effects where they sit under the reference instead of
  growing the key range past them, as Logic's own insert does.

## 0.15.0 — 2026-11-01

### Changed

- The Swift helpers are compiled once with `swiftc -O` and the binary reused, in place of a JIT run per
  call, so each helper's first use is slower; `swiftc` alone is enough. A new build removes the script's
  builds no run has used for a week. A cached binary that cannot run is dropped: with `swift` the script
  runs JIT for the rest of the process, with `swiftc` alone the call fails naming the script; the next
  process rebuilds it. A helper that does not answer in time is reported as an error naming it.
- A native map may carry a slider grid with no translation family; `settings` says it has no settings
  vocabulary and names `add-plugin`/`replace-plugin --set` and `automation --set`, and `swap-plugin` and
  `tracking-chains` treat it as no map.
- `--set`, `chains` and `automation --set` refuse a value that is not a finite number, and `swap-plugin`
  leaves a slot whose value, band or master gain is not one as it is; the first three refuse a number on
  a choices row (an On/Off or a popup) unless it is one of the row's choices. `settings --set` refuses a
  band spec with a word it cannot read as a frequency, gain, Q or slope.
- A value on a linear slider row (the dB and ms rows) lands on the row's nearest whole unit by Logic's own
  single-precision arithmetic, half up, whether or not that unit was sampled; Logic's re-save of eight values
  between a linear row's samples confirms the units. On a knob-shaped row a value midway between two
  sampled positions goes to the lower, or to the upper on the rows Logic was measured laying up
  (Compressor Attack, every frequency row of Channel EQ and Linear Phase EQ, every Multipressor band's
  Attack, Exp. Threshold and Exp. Ratio), and a value in a gap between the row's samples (Compressor Make Up, Noise
  Gate High Cutoff, the Multipressor's compression thresholds) to the curve's value at the nearest unit.
  `swap-plugin`, `tracking-chains` and `settings --set` land a measured row the same way; the
  vocabulary's step applies only to a row no map measures. An EQ band or master value past the target's
  slider is held to its end with a report line.

### Added

- Slider maps for Linear Phase EQ, Adaptive Limiter and the Limiter: `add-plugin --set`,
  `replace-plugin --set`, `chains` and `automation --set` put a value on the slider's nearer position, as
  for Channel EQ; the mastering example carries its Peak 3 Q as 0.8, written on the slider's 0.79.
- Linear Phase EQ is an eq-family translation target and source: `settings` reads its bands, `swap-plugin`
  carries bands into or out of it with nothing reported (its rows are Channel EQ's), bells by
  rising frequency as between any two EQs, and `tracking-chains` keeps making Channel EQ.
- Limiter Mode and AutoFilter's Dry Signal, Stereo Spread and LFO Rate (0.001 to 10000 Hz with Beat Sync
  off) are named in their tables, so `project` reads them and `--set` writes them by name. LFO Rate is read
  and written in Hz whatever Beat Sync says; with it on, how Logic shows the word is unmeasured.
- Public goldens for the instrument-slot width saves behind a stereo instrument add (ours and Logic's, for
  the channel and the outputs), the Limiter Mode popup, a Controls read of AutoFilter, the slider maps
  (Logic's re-saves of values off the grid and midway between the map's samples, four times on each of
  eighteen rows and once on twenty-three more, and lanes read at Logic's display), a Channel EQ carried
  into Linear Phase EQ, today's Sonible translation and AutoFilter with Beat Sync off.
- Public goldens for `strip-silence`, `songs --breaks` and `split-sections`: Logic 12.4's re-saves of
  short blank-born copies, which the tests rebuild and compare entry by entry and record by record.

## 0.14.0 — 2026-10-28

### Added

- `logic strip-silence`: the silent stretches cut out of the named audio tracks' regions and the
  cuts faded, on a copy; without `--out`, the plan.
  - `--threshold`, `--edge`, `--min-gap`, `--min-keep`, `--pad`, `--fade`, `--audio`.
  - `--ref`, `--band`, `--above`, `--gate`, `--window`: a mic full of bleed cut to where it is heard
    over the bleed its references predict (`--band` needs the swift toolchain).
  - `--against-band`, `--tilt-band` (or `auto`), `--tilt`: a sound kept only where it is louder in
    one band of the mic than in another.
  - `--spec FILE.json`: groups of tracks with their own settings in one run
    (`config/example-strip-silence.json`).
  - The region's own fades stay on its first and last piece; the cuts take `--fade`; pieces are
    named `<stem>.N` past the file's highest piece or `.N`.
- `logic songs`: a live set's songs found where the named tracks all stop, laid under a setlist and
  written as arrangement sections on a copy; `--breaks NAME` names the stops too.
- `logic split-sections`: the named tracks' regions cut at the edges of one section name's
  sections, the pieces inside moved to another track with `--to`; `--min-piece`.
- `regions --to-track N=TRACK`: a region put on another audio track, where it is in time.
- `arrangement --fill NAME`: a section over every gap between sections, to the end of the last
  region.

### Changed

- A slider ending on a word at one end — Mute, Off, mono, Fix or Click at the bottom, inf or Paradise
  at the top — carries its numeric end as a one-sided range: `add-plugin --set`, `replace-plugin
  --set` and `chains` refuse a number past it.
- `regions --split` names a piece of a piece `<stem>.N` past the file's highest piece or `.N`, as
  the cutters do, and refuses a region with a crossfade.

### Fixed

- `regions --split` writes on a project whose registry holds no run of the split's pair kind,
  numbers a piece past 255, writes the piece link Logic's own split writes on a name of any length,
  and re-anchors a region whose flex markers are an identity map's two anchors.
- `regions --split` on a faded region gives the fade-out and the selection to the new piece, as
  Logic's own split does.
- `arrangement --add` on a Logic 12.4 save whose arrangement track carries its two sequences
  empty writes into them.
- `markers --add` and `arrangement --add` no longer refuse a copy on the marker or arrangement
  track's own events.
- `quantize-drums`, `drums-to-midi`, `strip-silence` and `songs` on a copy read the copy's own
  audio, never the project it was copied from; `--audio DIR` is read first, and the latest take of a
  name is the one with the highest number (`#10` after `#9`).

## 0.13.0 — 2026-10-19

### Changed
- Depends on `pw-foundation~=1.0` (pf-core's foundation layer, split out and renamed) instead of
  `pf-core`; imports are `pw_foundation.*`. The gate config is `.pw-guards.toml`; `bin/run setup`
  wires the docs link, starter rules and editor links through `pw-setup`, and `bin/run pw-doctor`
  checks that wiring.
- Pins `groovebin~=0.6.0`, and `x32scene~=0.9.0` in the `rig` extra: the releases built on
  pw-foundation.

## 0.12.0 — 2026-10-11

### Added

- Ranges for the 2026-09-22 effect tables and Mastering Assistant, read from each slider's ends
  in Logic's Controls view: 1346 of 1785 parameters over 97 tables carry `min` and `max` (877 over
  41 before); `--set` refuses a number outside them, or holds it to the slider's ends with a note
  where the plug-in's slider is mapped. A display in s or kHz over a ms or Hz word counts as the
  word's unit.
- A parameter table for the Limiter (Gain, Lookahead, Release, Output Level, True Peak Detection),
  so `project` reads it, `--set` dials it and `chains --verify` compares it.

### Changed

- `chains` holds every configured plug-in value — a channel-keyed chain's and a strip-referenced
  chain's `pre`/`post` donors' alike — to its table's measured range and, where the plug-in's
  slider is measured, puts it on the slider's nearer sampled position, as `--set` does; outside
  either it is refused. The shipped mastering example's Peak 3 Q is 0.79.
- `chains --verify` reads the output channel as the "Stereo Out" strip the driver finds, not
  the file's "Output 1-2", so a chain on the Stereo Out is compared.
- `tracking-chains` keeps a slot holding one of Logic's own with no float block (I/O, Auto Sampler,
  the sampler family, a stateless Remix FX, Alchemy).
- A slot is identified by its header first, so `swap-plugin`, `tracking-chains`, `automation`,
  `transplant` and the donor library's instance-id measuring tell the Studio instruments and the
  sampler family apart, with or without a float block. `swap-plugin --from` reaches them, Drum Kit
  Designer, External Instrument and I/O by name or four-letter code; a type id or code several
  plug-ins share (`InWr`, `147`) is refused.
- Pitch Shifter's Cents (-50..50) and Tape Delay's Stereo Spread (-100..100) are sliders, not toggles;
  Channel EQ's and Linear Phase EQ's `Master` row is `Master Gain`, a dB row (-24..24); `--set` and
  automation lanes name it `Master Gain`.
- AutoFilter's table drops Dry Signal; Vintage Tube EQ's Mid-Range EQ Low Freq reads and takes Hz
  (200..1000).
- `swap-plugin --plan` and `tracking-chains --plan` run the edit in memory over every alternative
  the write edits, the input's own flaws tolerated as the write tolerates them: a slot the write
  would leave as it is, the plan leaves too, and its lines are the write's. `swap-plugin`,
  `tracking-chains`, `chains` and `apply-template` refuse with `--plan` a bundle with no current
  alternative, as their writes do.
- A bundle with no ProjectData is refused by every writer before anything is copied.

## 0.11.0 — 2026-10-08

### Added

- `plugins`, `project` and `manifest` name every one of Logic's own plug-ins from the slot itself:
  its 27 instruments, including the ones with no float block (Sampler, Quick Sampler, Drum Kit
  Designer, Alchemy, Sample Alchemy, the Studio instruments, External Instrument), ChromaGlow,
  EVOC 20 TrackOscillator, Auto Sampler, I/O and Mastering Assistant.
- `plugins` lists a channel's MIDI effects, marked `MIDI FX`; `--json` carries `midi`.
- `chains --verify` opens a written copy in Logic Pro, reads each chained channel's plug-ins in
  their Controls views and compares every row with what the tables decode from the file; one
  line per slot, matched or the rows that differ. macOS, from a checkout; it saves nothing.
- Pedalboard's 35 stompboxes are named as pedals when one sits alone in a slot (Auto-Funk, Blue
  Echo, …), by `plugins`, `project`, `manifest` and `donors`, which files each as a donor of its own.
- `donors` harvests Logic's instruments, and `add-plugin --at 1` and `replace-plugin --at 1` put
  one on a software instrument channel. The instrument keeps the width it was saved at: the
  channel's input follows it, and its width too when no effect comes after.
- `transplant` moves a channel's instrument with its chain and gives the destination the source
  channel's width.
- Parameter tables for 33 more of Logic's own plug-ins: 20 instruments (ES1, ES2, ES E, ES M,
  ES P, EFM1, EVOC 20 PolySynth, Retro Synth, Sculpture, Ultrabeat, Drum Synth, Klopfgeist,
  Vintage B3, Vintage Clav, Vintage Electric Piano, Vintage Mellotron and the four Studio
  instruments), eight MIDI
  effects (every one but Scripter), ChromaGlow, EVOC 20 TrackOscillator, Alchemy, Sample
  Alchemy and Mastering Assistant. `project` reads them; `add-plugin --set` and
  `replace-plugin --set` dial them. A
  table can mark a word an integer (Vintage B3's drawbars), name a word past the float block by
  its payload offset (Vintage B3's lower manual, pedals and effects), and read a text state by
  key (Alchemy, Sample Alchemy — read-only; `--set` refuses them).

### Changed

- `project` and chain reports name one of Logic's own plug-ins by its slot, not by a plug-in name
  found in its preset string.
- `stack-create` makes a folder header as Logic does: it takes the members' parent pointer (the
  members keep theirs), Logic's colour for a new folder, and the object id a converted folder
  left behind when it sits where Logic's convert parks it — re-using its registry entry,
  index-table entry and sequence triple and dropping its parked mixer-order row — else the next
  id past the highest.
- `project` and `manifest` list Klopfgeist chosen on an instrument track; only the metronome
  channel's is hidden.
- The writers' validation checks an instrument channel's input byte against its instrument's
  width and a channel's MIDI effects for duplicate keys and indices; a channel with more than
  two MIDI effects and no archive to read its key base from refuses every slot write as
  unmeasured.
- `width` on an instrument channel leaves its input byte and its instrument alone.
- `add-plugin` refuses a MIDI effect, and `transplant` refuses an instrument onto a channel that
  is not an instrument's (`--force` writes it).
- `--set` refuses a parameter whose word is named by row order alone; `project` marks such a
  value `*`.
- `add-track` puts a new audio track where Logic's New Audio Track does: on the lowest free strip
  a track has used, mono or stereo, made stereo for a stereo track, else on a fresh strip at the
  first stub no track has used, so the unused stubs and the Preview strip stay after it. It no
  longer binds an unused stub, and it reports the strip it wrote.
- Ultrabeat's seven rows a later coded series had re-placed are confirmed by one save each; six of
  them move a second word far down the block, listed as linked, so `--set` refuses them as unmeasured.
- Chorus's and Modulation Delay's D-Mode read and write as Off and On (a checkbox over a word of 0
  and 100); Scanner Vibrato's Stereo Phase reads Free at its low end, is written by that name, and
  refuses a value past 360, its slider's ends on a stereo strip.

### Fixed

- Two rows showing one and the same step are told apart by a coded save, not by their order.
  Vintage Graphic EQ's bands are words 2 to 10 and Volume word 16; Vintage Console EQ's Mid
  Gain, Low Gain and Volume are words 2, 4 and 15; Channel EQ's EQ Scale Shift is word 49;
  Multipressor's Band 1 Solo is word 57. Rows no word moves alone with are not named: Vintage
  Graphic EQ's 16.0K, Vintage Console EQ's High Gain, Channel EQ's Oversampling,
  Multipressor's Band 2 Solo, Tru-Tape Delay's Time.
- ES2, EVOC 20 PolySynth and EVOC 20 TrackOscillator, whose blocks do not follow their rows,
  carry only rows a value, coded or one-row save names; a one-row save that moves one word alone
  names it (ES2's Macro Tuning is word 2, Sculpture's Env2 Target 1 Enable 272), a word two rows
  move alone stays unnamed. ES M's Filter Decay rows are in ms and Mastering Assistant's High
  Freq in Hz, as their words are.
- `--set` writes Vintage B3's lower-manual drawbars with the float Logic keeps beside each
  (`mirror`), refuses a row that moves other words too (`linked`) and refuses NaN and infinity.
- `add-plugin` appends after an effect Logic saved two keys under the reference (an instrument
  channel with one effect) without writing that effect twice.
- `chains --verify` pairs each slot with Logic's strip by the short name the slot header
  carries (`AdLimit`, `Multipr`), reports a slot Logic shows that the file's slots do not pair
  and a named track with no native slot, resolves a track header through the arrange row bound
  to it (a renamed track, a header bound to another channel), opens a scratch copy of the bundle
  so Logic's autosave never touches it, and refuses up front when any of the driver's four tools
  is missing.
- `project` and `manifest` find the metronome's channel through the Environment's Click object
  and the project's track count, so a save whose mixer-order list is the guess without one still
  hides the metronome's Klopfgeist alone.
- `stack-create` takes the lowest object id a converted or deleted track left behind, wherever
  Logic parked its entries, as Logic's own create does; `add-track` takes a deleted audio or
  instrument track's id for a new audio track, as Logic's New Audio Track does.
- `--set` writes an ES2 MM Amount, whose move in Logic also moves the next word: Logic derives it
  on load. A linked row of any other shape is still refused.
- A second coded series over the rows ES2, the two EVOC 20s and Sculpture could not place, or had
  placed by order alone, names or confirms 112 more rows; coded series over every table's rows
  placed by order alone confirm or move all but 25 of them; one-row saves name 12 rows no coded
  series could and the three an effect shows on a stereo strip alone. A coded row is named only
  where Logic's Controls view showed the row's own move, and never at a word Logic derives from
  another row's. 1781 parameters named over every table.
- The instrument, MIDI-effect and re-measured effect tables carry each slider's measured ends
  as the parameter's range (877 parameters); `--set` refuses a number outside them.
- A row an instrument's Controls view repeats with no section header between the copies is
  named by its block (Ultrabeat's `Env2 Attack X1`, `Lfo1 Mode`) or numbered (`Filter Decay (2)`).
- The Vintage Graphic EQ's bands read and write through the measured curve of their display
  (word 4.0 is 2.7 dB, not 2.0): `curve` points on a table parameter, from Logic's saves of
  one band at twelve slider positions.
- A parameter name keeps its sharp or flat: "Quantize C" and "Quantize C♯" are two parameters.
- `--set` writes every copy of a plug-in's state a save carries, not the first alone.
- A placement whose word disagrees with the number Logic showed at its default is not named.
- A project with a MIDI effect, or with a stereo instrument on a channel whose chain is mono, is
  no longer refused by the writers' validation.
- `width` on an instrument channel keeps the channel's own bits beside the width.
- `project` no longer lists a MIDI effect as an insert on a project whose slots start at key 2.

## 0.10.0 — 2026-10-04

### Added

- `levels` reads each channel's mute and solo: the listing marks a muted and a soloed channel,
  and `--json` carries `mute` and `solo`.
- `stack-create` takes a stack's header as a `--track` and makes a stack around that stack. A
  folder around any stack changes no routing; `--summing` around a folder stack sends the tracks
  the folder holds to the new bus, and around a summing stack sends that stack's aux there, as
  Logic's own does. Around a folder the new stack outputs to Output 1-2 and reuses no bus's aux,
  whatever bus the folder's tracks fed; the output names each output replaced.
- `stacks --move STACK:SUMMING` moves a stack into a summing stack: a summing stack's aux then
  outputs to the outer bus, a folder's tracks keep their outputs.
- `plugins` keeps Apple's `auval -a` scan and uses it again for a day while the two Components
  folders stay as they are and it lists every plug-in the project uses that one of them holds;
  `--rescan` runs it again.
- A write that leaves a routing loop — a channel that reaches itself through bus outputs and
  sends — prints a warning naming the channels and buses along it. The copy is still written.

### Changed

- `stack-create --summing` and `stacks --convert` take members that output somewhere other than
  Output 1-2: the stack outputs where every member did, or to Output 1-2 when their outputs
  differ, as Logic's own does, and the output names each member output replaced. A summing stack
  made inside a summing stack follows the same rule. Members that are the only channels on their
  bus get no new aux: that bus's own aux becomes the stack's main track, as in Logic, with no
  output changed.
- `route --output CHANNEL=Bus N` and `send --add` to a bus nothing uses put the bus in use as
  Logic does: the lowest free `Aux` comes into use fed from it (with no track), and the output
  says so.
- A track moved into a folder that sits inside a summing stack, or added there, keeps its
  output, as Logic's own drag leaves it; only a direct member of a summing stack is sent to its
  bus.
- `stacks --convert` carries a folder's Mute and Solo lanes onto the new header beside its
  Volume lane, and says when a muted folder's mute stays on the `Sub` strip, as Logic's convert
  leaves it.
- `stack-create` and `stacks --move` refuse a third level of stack: Logic nests stacks two
  deep. `stacks --convert` names a folder that holds a stack in its refusal.
- `docs/CAPABILITIES.md` says what each command does, in plain words; the generated table and
  the evidence per command are in `docs/EVIDENCE.md`.
- A new folder stack takes the lowest `Sub` strip that is out of use, as Logic's own does, and
  a new strip after the highest otherwise. A strip left with a level or a mute comes back at
  0 dB and not muted; one carrying a pan, a solo, an insert or a send is refused.
- `stacks --move-out` sends a track that lands as a direct member of a summing stack to that
  stack's bus, as Logic's drag does.
- A new summing stack's header takes its first member's colour, as Logic's does; `--colour`
  sets another.
- logicxkit depends on `pf-core~=0.25.0` and `groovebin~=0.5.0`. The `rig` extra pins
  `x32scene~=0.7.0`.

### Fixed

- A track, stack or convert no longer leaves index-table entries off their track's place in
  mixer order, which Logic re-laid on the next open.
- A summing stack whose main track is an ordinary aux track is read as a stack by `stacks`,
  `project` and the writers that take a stack by name.
- `stacks --convert` in a project with no free `Aux` strip no longer leaves the folder's `Sub`
  strip in use, which the write gate refused.
- A project Logic saved after `add-track --instrument` on a project with no plug-in is no longer
  refused by the writers ("keyed archive 2, expected at key 13").
- `add-track --instrument` on a project with no plug-in keys the new channel's record where
  Logic's own New Software Instrument Track does.
- A group whose member events Logic left out of a save is no longer counted as a group problem:
  a switched-off group has none, and a Logic 12.4 save can lack every Volume event.
- `automation` no longer lists a group's member events as lanes on a track with no name.
- `plugins` says when `auval -a` left out a plug-in that a Components folder holds, instead of
  reporting it missing.
- A new aux track's arrange row carries what Logic's own aux rows do when the session had no
  aux row to pattern it on.
- `stack-create` no longer refuses "Sub N already exists" where a `Sub` strip is numbered above
  every folder stack.
- `add-track` no longer fails with "max() iterable argument is empty" when the free audio
  channel it takes is the project's first.
- `stack-create --summing` over a track with no channel is refused by the track's name,
  where it failed with a bare number.
- A write to a project holding a track assigned to nothing is no longer refused with "song
  container says N rows": the write gate reads the arrange list by the project's track count.
- The write gate refuses a write that loses a group member's event.

## 0.9.0 — 2026-10-03

### Added

- `stacks --flatten STACK` takes a folder or summing stack apart as Logic's Flatten Stack does:
  the header's row goes, the members come up a level and keep their routing.
- `stacks --convert STACK` makes a folder stack a summing stack as Logic's Convert Folder Stack
  to Summing Stack does: a new header on the lowest free `Aux` fed from a free bus, the members
  routed to it, the `Sub` strip out of use with the folder's level left on it (the output says
  so), the folder's Volume lane moved onto the new header. A folder inside another folder converts
  too. Refused, each named: a folder with another lane or an insert, and members that output
  anywhere but where the new aux will go.

### Changed

- A bundle holding an alternative an earlier Logic saved beside a current one is written: the
  current alternatives are edited, the earlier ones left as they are and named in the output. A
  bundle with no current alternative is still refused. `--plan`, the listing a write prints and
  a `--src`/`--from` source read the alternatives the write edits.
- The modules under `logicxkit.logic.services` sit in eight subpackages (`stream`, `mixer`,
  `translate`, `arrange`, `song`, `regions`, `midi`, `project`): `logicxkit.logic.services.insert`
  is `logicxkit.logic.services.mixer.insert`. `logicxkit.logic`'s own names are unchanged.
- `apply-template --plan` plans a template stack of tracks the plan adds, saying how many are
  added above it, instead of refusing it for members the session lacks.
- `stack-create --summing` puts its header on the lowest free `Aux` stub, as Logic's own Create
  Track Stack (Summing) does; a fresh strip after the highest only when none is free.
- `replace-plugin --translate` from a Neutron whose read element is bypassed puts the native in
  bypassed, and the plan says so.
- A Multipressor band into a Pro-MB band crosses as one side, its expander when the compressor
  is neutral, and the plan names the side; that side's automation lanes carry (the expander's
  threshold, ratio and reduction onto an expand band), the other side's are dropped with the
  reason.

### Fixed

- A track or stack that `add-track`, `stack-create` or `apply-template` adds starts with no
  automation lanes, not a copy of another track's.

## 0.8.0 — 2026-10-02

### Added

- Projects saved by Logic 11.2 are read: tracks are named, channels bound and routed. One
  serves as an `apply-template` template, its chains aside; every writer still refuses one as
  the project to change.
- `rename`, `add-track --name` and `stack-create --name` take a track name outside ASCII (1 to 127
  bytes of UTF-8, with a visible character), and a track is found by name whether the argument is
  composed or decomposed.
- Send levels in dB, with the send's mode and bypass: `send --set CHANNEL=BUS` and `send --add`
  take `--level DB`, `--mode post-pan|post-fader|pre-fader` and `--bypass on|off` (which need one of
  them), and `manifest` lists each send's level, mode and bypass.
- Faders in dB: `levels --fader CHANNEL=DB` and `--pan CHANNEL=N` set them, and `levels` and
  `manifest` list every fader in dB to the hundredth.
- `automation` lists a plug-in parameter lane by the name `--set` takes (`slot N NAME`) with its
  plug-in and each point in the parameter's own unit; `--json` gains `plugin`, `name`, `unit`
  and each point's `in_unit`.
- `stack-create --summing` makes a summing stack: an aux fed from a free bus, the members routed
  to it. Members that output anywhere but where the aux will are refused.
- `stack-create` makes a stack inside a stack, from tracks that are direct members of one.
- `stacks --move` moves a track into a summing stack, its output sent to the stack's bus, and
  `stacks --move-out TRACK` takes a track one level out of its stack. A track that enters a
  summing stack at any depth, added, moved or stacked there, outputs to its bus; one moving
  within it keeps its output.
- `markers`, `arrangement` and `group` write a name outside ASCII (a group's up to 63 bytes of
  UTF-8); a marker or section name cannot start `{\rtf`.

### Changed

- The write gate refuses an edit that leaves an in-use channel bound to no track.
- `--stack NAME` and `stacks --move` refuse a name two stacks share, and take `NAME (Sub 1)` or
  `NAME (Aux 9)`.
- `route` and `add-track` write a channel's routing index words with its UUIDs.
- `route --input` gives a mono audio track one input and a stereo one a pair, and refuses
  the other way round.
- `send --add` without `--level`, `--mode` or `--bypass` makes the send Logic adds: −∞ dB,
  post pan, on. A second send to a bus the channel already sends to is refused.
- `apply-template --plan` says when the run can do channel ops it did not list.
- For code that imports the library: the record stream (`HEADER`, `project_records`,
  `reassemble`, `ProjRecord`) is `logicxkit.logic.services.stream`, channel-record facts are
  `services.mixer`, slot facts `services.slots` and plug-in names `services.plugin_names`;
  `services.insert` keeps `insert_slots` and the width writers. `logicxkit.logic` exports the
  same names as before.

### Fixed

- `add-track --instrument` no longer writes a copy Logic refuses to open ("The operation could
  not be completed.").
- `add-track --instrument --stereo` makes a channel that stays stereo in Logic.
- A marker or section that Logic renamed to a name outside ASCII, and one whose record carries
  bytes after its text, no longer reads as unnamed; a group's name outside ASCII reads as Logic
  shows it.
- `stacks` and `manifest` no longer list an aux track inside a folder stack as an empty summing
  stack.
- A track name of any length reads.
- `toolbar --from` a project with no `DisplayState.plist` says so instead of failing.
- `apply-template` moves a track into the session stack the template's stack header pairs
  with, not the last stack of that name, and refuses when two share the name and neither pairs.
- `apply-template` no longer routes a track to a bus whose return it could not place.

## 0.7.1 — 2026-09-30

### Changed

- logicxkit depends on `groovebin~=0.4.1` and `pf-core~=0.24.0`. The `rig` extra pins
  `x32scene~=0.6.0`, the first x32scene on that pf-core.

### Fixed

- Track names outside ASCII read as Logic shows them (Logic 12.4's save,
  `names-non-ascii-logic`). 0.7.0 dropped such a track's object, so an `add-track` above its
  channel left its mixer index stale and the write gate did not see it. An object whose name is
  not UTF-8 text stays in the reader with no name. Writing a name outside ASCII is still refused.

## 0.7.0 — 2026-09-29

### Added

- `logic add-plugin --plugin NAME --channel LABEL | --stack NAME [--at N]` puts a plug-in from the
  donor library into mixer slot N of a copy (from 1, empty slots counted; after the last without
  `--at`). An empty slot takes it where it is; an occupied one moves it and every later slot down,
  with their automation lanes and Smart Control mappings. On an instrument channel slot 1 is the
  instrument: an effect is refused there and an append lands at slot 2. `--bypass`,
  `--side-chain NAME` and `--set NAME=VALUE` set the slot up on the way in. Each copy gets its own
  instance id where the plug-in's id bytes are measured; Logic gives the rest one on load. A
  third-party plug-in is refused on an audio channel of the other width unless the library holds
  that width, and so is one of Logic's own whose other width is unmeasured (Binaural
  Post-Processing, Correlation Meter, Direction Mixer, Stereo Spread and Pedalboard's Tru-Tape
  Delay go on stereo channels only); `--force` writes past a width or class-version refusal.
- `logic remove-plugin --at N` takes the plug-in in mixer slot N out and moves the later slots up
  with their lanes and mappings; the removed slot's lanes and mappings go with it. Removing an
  instrument leaves slot 1 empty.
- `logic replace-plugin --at N --plugin NAME` puts another plug-in in the slot. `--translate`
  carries the old slot's settings, side chain and automation lanes across through the family maps
  and reports what has no analogue, was clamped or is approximate; `--keep-automation` leaves the
  lanes as they are; with neither, the lanes are dropped with a line, and so is the side chain.
- `logic settings PROJECT` lists every slot's settings in its family's terms — compressor, gate,
  EQ by band, multiband by band — by mixer slot. Maps: Logic's Compressor, Noise Gate, Channel EQ
  and Multipressor; FabFilter Pro-C 2, Pro-Q 4 and Pro-MB; sonible smart:comp 2 and smart:gate;
  iZotope Neutron 5 (compressor, gate and EQ). `--set NAME=VALUE` or `--set "band N=<shape>
  <frequency> …" --channel LABEL --at N --out DIR` writes one slot of a copy (Logic's own and the
  FabFilter plug-ins; sonible's and iZotope's are read only); a band edit changes that band only.
- Parameter tables for 66 of Logic's own plug-ins and packaged donors for 71, at both widths where
  Logic has two. `project` names a slot's parameters from them; `add-plugin --set` dials them, each
  value held to the slider's measured ends (with a note) and put on the slider's grid, where Logic
  keeps it on load. Plug-ins that share a block type (Tape Delay and Echo, Phaser and Microphaser,
  Pedalboard and its stompbox) are told apart.
- `logic automation --set "TRACK:slot N NAME=V@BAR,…"` (and `--clear`) writes a plug-in parameter
  lane by mixer slot and parameter name, in the parameter's own unit: Logic's Compressor, Noise
  Gate, Channel EQ and Multipressor through their measured sliders, a third-party plug-in through
  its AU table. TRACK is the track's name or its mixer label. A value past a native slider's end is
  held there with a note; a value or bar that is not a finite number is refused. The listing names a
  plug-in lane `insert N parameter M`, and `--json` carries `slot`.
- `logic swap-plugin --from NAME --to NAME --out DIR`: every slot holding one plug-in replaced
  by another across the project (`--channel`/`--stack` narrow it), settings carried through the
  family vocabulary, side chains and automation lanes with them, a slot whose settings cannot
  cross left as it is with the reason; `--plan` writes nothing. A `--from` no slot holds, or one
  naming the `--to` plug-in, is refused before anything is written. Logic-confirmed (`swap-*`).
- `logic tracking-chains PROJECT --out DIR`: a project's chains made low-latency and native on a
  copy — every third-party slot with a map becomes Logic's own of its family with the settings
  carried (Neutron 5 one native per live element), the rest removed unless `--keep-unmapped`,
  the natives carrying lookahead bypassed unless `--keep-lookahead`, one it made from a
  third-party (a Pro-MB's Multipressor) too; `--plan` writes nothing.
  Logic-confirmed (`trk-*`).
- Side chains: `plugins` shows each slot's source; `add-plugin` and `replace-plugin --side-chain
  NAME` set one by the name of a track (audio or instrument), a bus or an aux return, or as
  `Input N`; `transplant` and `apply-template` carry each slot's side chain to the channel of the
  same name in the destination, or clear it with a report line.
- `logic donors PROJECT [--as NAME]` harvests third-party plug-ins, one donor per plug-in, width
  and class version; `--refresh` replaces the donors the library already holds.
- `logic transplant --stack NAME=SRC_LABEL` puts SRC_LABEL's slots on every member of a folder
  stack.

### Changed

- The write gate (`services/integrity.py`) also refuses a strip reference placed outside its
  channel's records.
- `config/example-chains.json` and `config/example-strips.json` run as shipped from a checkout
  against the strips under `tests/corpus/strips/` (`LOGICXKIT_STRIP_ROOT=tests/corpus/strips`),
  exported by `strip-save` from the public corpus; `build` names a missing strip and the root it
  looked under.
- `logic transplant` from one source to several channels gives each copy its own instance id and
  refuses the fan-out when it cannot; a third-party slot onto an audio channel of the other width
  is refused (`--force` writes anyway). The destination's plug-in automation lanes are left as
  they are.
- `logic donors` in an installed copy refuses until `LOGICXKIT_DATA` or `--library` names a
  folder.
- Every writer refuses a result whose channel records are out of owner order, whose plug-in
  record's slot index disagrees with its key, or whose channel archive sits off its key.
- The packaged Space Designer donor names a neutral impulse-response path: choose the IR again
  after `add-plugin`.
- The package's own data files win over the data root's of the same name: record templates,
  native donors, parameter tables and translation maps. The data root adds what the package lacks,
  and `logic donors` into it leaves the plug-ins the package ships.
- A translation from a Pro-C 2 reports its style, range and hold as not carried, and one from
  Logic's Compressor its circuit type.
- Every writer refuses a project Logic 12.3.1 did not save (file format 2513) before anything is
  copied, naming the alternative and the format it found; a project from an earlier Logic is
  opened and saved in the current one first. The readers run on any save.

### Fixed

- A spec's `auto_release` and `limiter` set the Compressor's Auto Release and Limiter On; 0.6.0
  wrote `auto_release` to Limiter On and `limiter` to Limiter Threshold. A strip or chain 0.6.0
  built from a spec with `auto_release` has the Limiter on and Auto Release as the donor held it:
  rebuild it.
- `add-track`: a fresh channel record goes in owner order and carries the project's mixer-wide
  fields (the slot base, the shown-slot count and four more) instead of its template's, a fresh
  aux the values of Logic's own new aux channel strip, and an instrument track's default records
  are keyed to the project. 0.6.0 could write a project where Logic dropped every plug-in on load,
  or the plug-ins of Audio 1 and the Stereo Out after ten adds, or, with an instrument track, one
  Logic would not open.
- A third send on a channel of a project whose slots start at key 2 (`send`, `apply-template`,
  `migrate`) moves the project to base 4 first; 0.6.0 put it on slot 1's key and Logic dropped the
  plug-in there.
- `apply-template`'s `refs` op onto a channel carrying no strip reference puts the record among
  that channel's own; 0.6.0 put it at the end of the file, on no channel.
- Every writer's copy leaves `Alternatives/*/Autosave` behind. A source open in Logic carried its
  pre-edit autosave into the copy, and Logic offered that version on open.
- `project` listed a slot's second state copy — the one Logic writes after the live block — as
  another plug-in, under its parameter table's names.
- `add-plugin --set`, `chains` and the other slot writers patch a donor's state copies along with
  its block, as `build` does; a two-block donor kept the copy's old values, which Logic may load.
- `tracking-chains` keeps an instrument channel's instrument; a third-party or Apple AU instrument
  in slot 1 was removed as a plug-in with no native analogue.
- `strip-save -o` under Logic's own library is refused without `--install`, as `build` and `pst`
  are; 0.6.0 wrote there.
- A bundle without `MetaData.plist` and an `--out` naming a file are refused in a sentence, not an
  errno.
- `add-track --instrument --stereo` makes the instrument channel stereo; `--stereo` was ignored
  on an instrument track.
- `settings` and the translation notes print a value of 10,000 or more in full (`20000 Hz`, not
  `2e+04 Hz`).
- `add-track` whose pattern track has a stale index-table entry clones the entry from a track of
  the same kind; it could take an aux's or an instrument's.
- `au preset` and `au strip` refuse a missing path in a sentence (`no such file: PATH`), not an
  errno.
- `project`'s listing prints plug-in values without float32 noise (`0.0`, not `5.3e-15`);
  `--json` keeps the stored values.
- The tests run from an unpacked sdist or a git archive: the git-index checks skip there, and the
  cache-path test no longer depends on `HOME`.

## 0.6.0 — 2026-09-17

### Added

- `logic automation` reads track automation: each channel's lanes and points (fader points with the fader
  byte, plug-in parameter points with the 0..1 float and parameter index), and a region's own automation,
  from Logic's `*Automation` folders (the `automation-*` goldens); `--set`, `--copy` and `--clear` write a
  lane's points the way the Automation Event List does, Pan and the relative Volume lane included; Logic
  listed three lanes written onto the blank as written and re-saved them (`automation-ours-resave-logic`).
  A parameter point whose type word carries bit 14 (seen on a real song) reads as flagged rather than
  being dropped. A point's sub-tick fraction (head +2; Logic's region-border points sit half a tick
  off) is read, kept on a copy and written in Logic's own order, so the re-save is our write byte for
  byte but for Logic's selection byte; two points at one position are refused; a tick past the
  32-bit line is refused. The three write flags apply in the order typed.
- `logic stacks` reads a stack inside a stack (the member byte is the depth; a nested header lists among its
  parent's members, `--json` carries `depth` and `parent`), and `--move` puts a track or a whole stack into
  a nested stack, or a member one level out, matching Logic's own drags by membership, depth and stack
  index (the `nest-*` goldens); Logic re-saved a nested move as written (`nest-ours-resave-logic`).
  `reorder` and apply-template's moves carry a header's nested stack along with its members; `add-track`
  places a row inside a nested stack at its depth; a moved header keeps its expanded bit; `--stack` on
  `quantize-drums` and `apply-template` takes a nested stack's rows too; apply-template leaves a nested
  member one level per move.
- The packaged donor library carries Linear Phase EQ, Multipressor, Adaptive Limiter and Limiter
  (`bin/regen_data.py` harvests it from two corpus saves); `services/output_params.py` names the float
  indices Logic's one-knob saves moved, and `chains` names the three new plug-ins.
- `chains` takes a chain keyed by a channel name (`Stereo Out`): its plug-ins in slot order from declared
  donors, parameters by the names `output_params.py` measured or by an index inside the donor's block;
  `config/example-mastering.json`. Logic showed the example chain's values as written and re-saved it
  intact (`master-ours-resave-logic-13-0-1`). The chain is checked before the write — a name two channels carry,
  a channel keyed both by strip reference and by name, an index outside the block, a named parameter on a
  donor with a shorter block — and read back after it; `--plan` names the channel; `stereo` widens it; a
  `pre`/`post` parameter goes by name or index; a dialled parameter wins over a strip's float; any refusal
  discards the copy, and the structure gate compares against the file's own bytes.
- `plugins --validate` opens each listed third-party component with `auval -v` and reports one whose bundle
  has gone bad as broken, a hang past the timeout included; each component is announced as it is checked
  and the verdict read from auval's own failure markers.
- `patch` reads the fader and pan bytes from a patch's `#Root.cst` channel record (`PatchChannel.fader`
  and `.pan_byte`, after its other fields); five Library saves join the corpus (a fader step, an insert,
  a send, a summing stack).
- `add-track --stereo` binds the track's input to the `Input N-(N+1)` pair channel, as Logic's own New
  Tracks does with an interface attached (`tracks-stereo-pair-logic`); an even input number is refused.
- Logic's MIDI import pairs nested same-pitch notes first in, first out (`midi-nested-import-logic`),
  as groovebin's reader does; a tempo point's head +15 bit 0 is list-edit state Logic does not restore
  (`tempo-bit-cleared-resave-logic`).
- `plugins` runs the `auval -a` registry scan only when a slot needs it, and a scan past its timeout
  reads as unknown rather than ending the command.
- `midi` edits write a note's channel (a channel edit on a note read from the file took no effect);
  `--export` says which aftertouch and pressure events the file cannot carry; a note-off line is refused by
  name; the report counts duplicate notes; `--seed` refuses a non-decimal digit.
- Linear Phase EQ's cut bands name their third float `slope` (the order, dB/Oct ÷ 6), not a gain; the band
  stride is pinned by the default frequency ladder.
- 40 public goldens from session C (2026-09-16): the four output plug-ins on the Stereo Out and on a
  track with sixteen parameter saves, stack nesting, automation, a Session Player player change.

### Changed

- The public golden corpus is tracked in the repo under `tests/corpus/`, so a golden ships in the commit
  that adds its test. `bin/run fetch-corpus`, `tests/goldens/corpus.json` and CI's fetch step are gone;
  `LOGICXKIT_RESOURCES` names the owner's corpus only.
- `apply-template` repoints a strip reference per channel, so two session channels that share a reference
  may part ways when the template names them differently. The current template applied onto a tracked
  song re-saved in Logic with the identical row list and references (owner golden).
- `bin/run` no longer lets `.env` override a variable given on the command line.
- groovebin 0.3.0 is required; `logic beats` takes the pattern library's default path from it, so an
  empty `XDG_CACHE_HOME` reads as unset on both sides.
- `logic toolbar` discards its copy when a write fails, like the record editors; the DisplayState writers
  read back what they wrote.
- The sdist names its files: nothing gitignored under `config/` or `docs/`, no corpus, no golden tests;
  `tests/test_sdist.py` builds it and checks. `tools/stage_public.py` refuses a save whose project title
  lacks the neutral prefix or a name, key or note with a private word, and leaves autosaves out; the
  autosaves that had reached the corpus are gone. The sdist test also refuses a file git does not track.
- `header` and `controlbar` discard their copy when a write fails, as `toolbar` does.
- `chains` reports a channel narrowed to mono as narrowed, not widened.
- `plugins --validate` counts a component as passing only on auval's own success line.
- `apply-template --plan` names a strip reference the session carries and the template lacks, as a
  refused op; clearing one is not written.
- `docs/CAPABILITIES.md`: a three-column table, the catch per command under its own heading.
- `stacks` resolves a folder like every other command and reads each alternative with its own track count.
- The tempo word 27511 is on the owner's Tempo List adds only; the blank's created points carry 0, so
  it is read and kept as an unknown, not a create marker.
- `LOG_FILE` and `LOG_LEVEL` are documented in `.env.example`.
- `chains` reports a class v2 Channel EQ strip (51 floats) as an older layout written onto the current
  52-float block, not as a chain that differs from its strip, so `--strict` passes it; class v3 appended
  the one trailing float and indices 0–50 are the same layout.
- The owner's sessions and the stack-move and group saves are reached by manifest key, so the goldens
  line counts them and their facts come from the manifest.
- Every write command names the alternative in each line it reports, so one edit on a project carrying
  more than one no longer reads as several: `automation`, `beats`, `reorder`, `colour`, `rename`,
  `hide`, `add-track`, `stack-create`, `group`, `stacks --move`, `quantize-drums` and `drums-to-midi`
  join the ten that already did.

### Fixed

- The suite gates its own shape: `tests/test_test_layout.py` refuses a test defined below a file's
  `unittest.main()` (26 files had drifted there, so a direct run of one reported OK having collected a
  fraction of it), and `tests/test_declared_dependencies.py` refuses a `pyproject.toml` pin the venv does
  not hold — `pip check` reads installed metadata and cannot see that drift. The stale-bytecode purge
  covers `tests/` as well as `src/`.
- `tests/logic/test_alternative_labels.py` refuses a per-alternative step that reports without naming
  its alternative, whether it prints or appends to a list its caller prints.
- The writer's tick ceiling is pinned to its literal; the test read it from the module it checks, so any
  ceiling passed.

## 0.5.0 — 2026-09-15

### Added

- `logic midi` transforms — Logic's Transform window: `--select` by position (song bars), pitch, velocity,
  length and channel with `--set`, `--add`, `--mul`, `--min`, `--max`, `--random`, `--flip`, `--quantize
  position=|length=`, `--crescendo`, `--exp` and `--reverse`, and the presets `--humanize`, `--fixed-velocity`,
  `--velocity-limit`, `--random-velocity`, `--crescendo`, `--reverse-position`, `--reverse-pitch`,
  `--exp-velocity`, `--fixed-length`, `--max-length`, `--min-length`, `--half-speed`, `--double-speed`,
  `--legato`, `--staccato` and `--swing`, over the regions numbered after the project or every region on
  `--track`; `--seed` repeats the random moves. Swing puts every second grid line late by grid × (2·swing − 1),
  the tick Logic's Piano Roll wrote at 60% (`midi-qswing-60-logic`). A step that moves a note's position
  is refused on a region holding controller, bend or program events, which would stay behind. The
  arithmetic is groovebin 0.2.0's.
- `logic regions` reads and writes an audio region's Gain, Delay, Transpose, Fine Tune and Reverse (`--gain`,
  `--delay`, `--transpose`, `--fine-tune`, `--reverse`), the Fade-Out type (`--fade-out N=MS:CURVE:TYPE`), a
  crossfade into the region over it (`--crossfade`) and a region's colour (`--colour`), as Logic's own edits
  of one region wrote them (the `regions-b*` goldens).
- `logic drums-to-midi --hit TRACK=TERM:THRESHOLD` gives one track its own detector floor and `--velocity
  FLOOR..CEILING[:GAMMA]` maps the velocities onto a band.
- The `midi` and `regions` listings say `2 event(s), 1 played` when a MIDI split leaves a region holding more
  than it plays; `--json` carries `played`.

### Changed

- logicxkit depends on `groovebin~=0.2.0`.

## 0.4.0 — 2026-09-15

### Added

- `logic regions` edits a region by its listing number on a copy: `--move`, `--trim`, `--split`,
  `--loop`, `--mute`, `--rename`, `--fade-in`, `--fade-out`; the listing shows mutes, loops,
  fades and a split piece's first frame. CONFIRMED: Logic's re-save of copies carrying every edit
  kept each region, record, entry and split piece as written.
  A flexed region is neither trimmed nor split, and a MIDI split's second piece — which plays the
  parent's events from an offset — takes no `midi` edit. Regions playing one sequence take a mute each and no
  other edit; `midi --copy-notes` copies the notes a region plays. A region or marker number means the same
  region or marker in every alternative, refused where one lacks it.
- `logic markers`: the marker track, and `--add`, `--rename`, `--move`, `--delete` on a copy.
  CONFIRMED: reading matches Logic's Marker List on its five marker saves, and Logic's re-save of
  a copy carrying all four edits kept both markers as written.
- `logic migrate`: propose-map (or `--map`) and apply-template in one run into
  `CLAUDE migrated - <song>.logicx`, with a checklist; `--save-map` keeps the draft, and
  `--verify` has Logic Pro re-save the copy and compares the row lists. CONFIRMED: Logic's re-save
  of a migrated legacy session kept its rows as written.
- `logic midi` edits a region by its listing number on a copy: `--transpose`, `--velocity`,
  `--move`, `--delete`, `--quantize`, `--copy-region`, `--copy-notes`. CONFIRMED: Logic's re-save
  of a copy carrying every edit kept every region and event as written.
- `logic midi --remap [N=]SRC:DST` translates drum notes between groovebin's note maps (`gm`,
  `addictive-drums-2`, `drum-kit-designer`) and counts the notes left unmapped; `--map NAME` names
  each note's stroke in the listing. CONFIRMED by the same re-save.
- `logic beats place`: one pattern from a groovebin library as a MIDI region on a software
  instrument track from a bar, `--repeat`, `--map` and `--velocity`, on a copy; refused where the
  project's meter is not the pattern's. CONFIRMED by Logic's re-save (`beats-place-generate-*`).
- `logic beats compose`: a region per Intro, Verse, Pre-Chorus, Chorus, Bridge or Outro section
  from one group's patterns, `--fills` on each section's last bar, on a copy. CONFIRMED by Logic's
  re-save (`beats-compose-*`).
- `logic beats generate`: a seeded phrase picked bar by bar from library bars by kick and snare
  onsets, `--fills` every fourth bar, into a copy. CONFIRMED by the same re-save as `place`.
- logicxkit depends on `groovebin`, which owns the general-MIDI code: Standard MIDI File reading
  and writing, the note maps, the note transforms and the pattern library (`groovebin index`,
  `search`, `show`, `generate`); logicxkit keeps what writes Logic projects.
- `logic drums-to-midi`: hits in audio tracks as notes on drum-map keys, velocity from each hit's
  peak, in one new MIDI region on a copy, `--grid` to quantize and `--threshold` for the detector's
  floor; a WAV whose rate or frame count disagrees with its file record is refused. CONFIRMED: Logic's
  re-save of a copy written over a real drum take kept the region and every note.
- `logic quantize-drums --bars FIRST-LAST` re-quantizes only the hits in those bars and keeps
  every other marker block. CONFIRMED: Logic's re-save of a `--bars` copy of a take it had quantized
  itself kept every marker list and the drum group.
- The integrity gate refuses a write that loses a region entry, moves one to another track,
  changes the file an audio region plays, adds region records past the file records or the
  reverse, leaves a region's sequence slot unregistered (a lost registry included), breaks
  marker-block framing, strips a flexed region's markers, puts markers on a MIDI region, writes
  marker targets out of order, or leaves more RBA Sequences that no region names.

### Changed

- `logic midi` numbers regions across the song, keeps the numbers under `--track`, and `--json`
  carries them as `number`.
- A write by a CONFIRMED command prints the DERIVED notice when it uses a flag that is not yet
  confirmed.
- `logic midi --region` puts a MIDI region only on a software instrument track.
- Region, sequence and audio file names outside ASCII are written as Logic writes them (UTF-8
  with a byte length; UTF-16 LE with a unit count), library pattern names included.
- `logic quantize-drums --grid` takes 4, 8, 16 or 32, the measured values, and defaults to each
  region's own Quantize value under `--bars`.

### Fixed

- `logic regions` and `logic midi` read a split's second piece from its own record and file
  (entries pair with records by slot word and piece number), a MIDI split piece's events at the
  time Logic plays them (its sequence offset), the loop flag from the right bit (edited regions
  no longer show as looped), and file names by their UTF-16 unit count.
- `apply-template --map` keeps pairing a `Name (Sub N)` row after the run's own stack creation
  renumbers the Sub strips.
- `apply-template` on a project with several alternatives writes nothing unless the map fits the
  first alternative, and a later alternative the map does not name keeps its bytes.
- A map file round-trips track names with outer spaces or two spaces before `#`.
- Every writer gives each alternative its own track count.
- `stack-create` and `apply-template` keep a later Sub strip's label equal to its number, and
  pattern a new folder stack on the highest folder stack, never a summing stack's Aux.
- The onset detector (`quantize-drums`, `drums-to-midi`) finds a hit in a file's first samples.
- `logic quantize-drums` treats a region whose slot names an RBA Sequence as quantized, so it never
  gives it a second one.
- `logic quantize-drums --bars` on a project Logic quantized itself: a member whose marker list
  holds only the two anchors takes the reference region's hits, and the drum group is reused when
  every member with audio regions is in it, instead of a second group being made.
- The `logic midi` and `logic regions` listings read the project's track count, and print `-` for
  a track name an old project does not carry.

## 0.3.0 — 2026-09-14

### Added

- `logic quantize-drums`: the live-drum quantize on a copy without Logic — the drum group with
  Editing (Selection) and Quantize-Locked (Audio), other groups off, Q-Reference on the
  reference tracks, flex Slicing, and one flex marker per hit found in the reference audio with
  its target on the 1/N grid (`services/onsets.py`, `flexmarkers.py`, `quantize_drums.py`).
  CONFIRMED: Logic re-saved a written take with every marker intact.
- `logic regions` reads a region's first frame within its file.
- `midi --region` and `regions --audio` place their entry correctly on a project whose regions
  carry flex markers.
- `logic regions` maps an entry to its region record by ranking the counters of every audio
  entry in every sequence, take folders included; the earlier base-offset rule mislabelled a
  project with take folders.
- `logic quantize-drums` takes a reference's audio from the file named after its region,
  handles member regions that start at different bars, and names the files it used.
- `logic project` names a native insert from its type id when the slot carries no name string,
  as `plugins` does; a built patch's eight inserts read as eight.
- The drum-quantize onset detector is tuned against the transients Logic marked across four
  grids: 78% of them found, 88% of its own among them (was 55% and 90%).
- The package carries Logic's own record templates and native plug-in donor slots, regenerated
  from the public corpus by `bin/regen_data.py`, so `add-track`, `stack-create`, `send --add`,
  `arrangement --add` and native `chains` work after `pip install` alone; a data root
  (`LOGICXKIT_DATA`) still takes precedence, and `chains` reads both donor libraries.
- `stack-create` works on a session with no stack, patterning on Logic's own first stack;
  `arrangement --add` makes the arrangement track when the song has none; `send --add` works on
  a project with no send to clone.
- `logic midi` reads a song's MIDI regions — notes, controllers, program changes, pitch bends,
  loop flag — and `--export` writes a format-1 Standard MIDI File.
- `logic plugins` names every slot's plug-in and reports which third-party components this Mac
  lacks, for one project or a folder of them.
- `logic patch` reads a Library patch bundle — its nodes, each channel's settings, strip and
  plug-ins — in both shapes Logic writes.
- The group-events loss reported on 2026-09-08 does not reproduce on the blank-born project;
  `tests/goldens/test_groups.py` pins create, assign, add, assign.
- `logic midi --region` and `--note` write an empty MIDI region and notes on a copy; Logic re-saved
  one with its notes intact.
- `logic regions` reads every MIDI and audio region with its file record (name, format, frames,
  rate, channels, bits); `--audio` imports a PCM WAV at the project's rate as a region.
- `logic sessionplayer` reads a Session Player region's drummer, preset and settings (the JSON in
  its record) and its generated notes; Complexity, Fill Amount and Swing pinned by one editor
  move per save.
- `logic patch --build` writes a patch bundle from a `.cst`, into Logic's own library only with
  `--install`; a built patch loaded from the Library with all its inserts.
- Nine more public goldens: a third send and the slot base it moves to 4, the Signature List's
  meter and key creates and edits after bar 1, and a Tempo List point and its edit.
- Sixty-two more public goldens: MIDI region writes and their re-saves, audio region writes and
  a re-save, three audio imports, a Session Player track and three settings, a Library-saved
  patch and a built one loaded.
- `tools/driver` and `tools/stage_public.py`: the accessibility driver that records goldens from
  Logic, with the recipe and the traps; CONTRIBUTING describes recording one.
- Forty-three public goldens: the arrangement track and sections, an instrument track, a track
  header click, eight native inserts, MIDI events one field per save, meter changes, and
  Logic's re-saves of route, transplant, bypass, send, stack-create, arrangement and reorder
  outputs.

### Changed

- `tempo --add` and `--ramp` write each point's time word (data +8, 1/2000 s from the SMPTE
  origin) as Logic computes it; Logic's own points and curve runs match to the digit.
- `route`, `transplant`, `bypass` and `reorder` are CONFIRMED: Logic re-saved one write of each
  with the written bytes intact.
- `logic donors` names Logic's plug-ins that ship without factory presets (Gain, EnVerb).

### Fixed

- `logic regions --audio` numbers an import as Logic's own imports do — entry word, record header
  slots, file ordinal and link chain, registry entry, current and selected marks — and refuses a
  project whose audio regions are in any other layout, or a WAV whose name it already holds,
  before anything is copied. Logic re-saved two such imports with every region record kept.
- `logic midi --note` goes into the region on the named track that holds its bar, never another
  track's region at the same tick, and is refused when no region or several hold it.
- `logic midi --region` writes a region's length and track for a name of any length; Logic
  re-saved regions named four and nine bytes long as written.
- `logic midi --export` writes the song's tempo map and time signatures, and refuses events
  before bar 1 instead of raising.
- `logic quantize-drums` reads 32/64-bit float and extensible WAVs, and refuses a song whose tempo
  changes and reference audio with no hits.
- `logic patch --build` refuses a file that is not a channel strip, leaves nothing behind when it
  fails, and replaces a bundle with `--overwrite` only once the new one is complete, exiting 1
  with the path of a replaced bundle it could not remove.
- A channel's group field is a bitmask, one bit per group: `logic group` reads a channel that
  is in several groups, or in group 3 or higher, as Logic does; `--create` keeps a member's
  other groups, `--assign` moves it out of every other one.
- `logic group` shows a switched-off group and `--group N --on/--off` sets it (flags bit 31).
- `logic regions` reads a recorded project's regions: the entry counter's base, the flex
  marker blocks after a flexed entry, and a flexed audio region's RBA sequence is not a MIDI
  region.

## 0.2.0 — 2026-09-12

### Fixed

- `validate_project` checks third-party plugin slots for duplicate keys and index collisions.
- `apply-template` places each added track after the one added just above it, so a run of new
  tracks lands in template order in one pass.
- `stacks --move` and `levels --to` write through the integrity gate; a refused result is
  discarded.
- A project writer whose step fails part-way discards the whole copy, including alternatives
  it had already written.
- `logic project` reads a channel's inserts from its plugin-slot records at slot base 2, 3 or 4;
  a plugin name in a property record, such as an aux's input source, is not an insert.
- `logic header` computes the header width from the project's own name-column width and never
  below Logic's 180-pixel floor, and says when a width grown from one stored on that floor is
  an estimate.
- `logic controlbar` keeps a project's stored button order and inserts a newly shown control
  where Logic does.
- `logic stacks` reads summing stacks (a grouping header bound to an Aux with members under
  it) as well as folder stacks; `--move` refuses a summing stack.
- `logic reorder` moves a stack header together with its members, and refuses to move a row into
  or out of a summing stack.
- `apply-template` moves a project's slot keys from base 2 to 4 only when a channel carries a
  send at key 2.
- Bar numbers given to `arrangement`, `tempo` and `signature` follow the song's time signatures.
- `logic arrangement` refuses a non-ASCII section name.
- `build` and `pst` refuse Logic's own library without `--install` whatever
  `LOGICXKIT_AUDIO_MUSIC_APPS` is set to, and refuse under the folder it names.
- `build`, `verify` and `pst` refuse a preset name that is not a plain file name.
- `logic pst` marks a failed preset `!!` and exits 1.
- `apply-template` without `--out`, `--plan` or `--propose-map` exits 2 with a message.
- A quoted `~` expands in every path argument, including lists such as `recdiff --baseline`.
- A JUCE plugin state nested past the recursion limit decodes to nothing.
- Scanning a file for embedded plists takes one parse per plist.

### Added

- `apply-template --plan` names the session tracks the template has no counterpart for.
- `chains` and `levels --to` are CONFIRMED.
- Sends read their level (`Send.level`, `Send.level_exact`).
- Leaving a group is measured against Logic's own No Group save.
- The slot base is read from the channel records' own word when they agree, and follows the
  number of sends (2, 3 or 4).
- `bin/run fetch-corpus` downloads the public golden corpus; `LOGICXKIT_REQUIRE_GOLDENS=public`
  and `LOGICXKIT_GOLDENS=owner` steer the goldens between the two corpora.
- `logic image --overwrite`; without it an existing file is kept.

## 0.1.1 — 2026-09-11

### Fixed

- The headless AU host finds `auprobe.swift` inside the installed package, so `au params` and
  state decodes use it.

### Added

- `docs/README.md` (documentation index), `docs/INSTALLATION.md` and `docs/commands.md`.
- `py.typed`: the package is annotated and now says so to type checkers.
- `aulatency.swift` is documented in `src/logicxkit/au/README.md`; it ships in the wheel and
  is run directly with `swift`.

## 0.1.0 — 2026-09-10

First public release.

### Added

- `logicxkit logic` — Logic Pro channel-strip (`.cst`) build and decode, read-only `.logicx`
  project analysis, and writers for the track list, stacks, groups, sends, routing, channel
  levels and width, arrangement, tempo, time and key signatures, transport modes, metronome,
  track headers, control bar, toolbar and Logic's own settings. Every project-mutating command
  requires `--out` and works on a copy.
- `logicxkit logic apply-template` — migrate a session onto a template, pairing by Environment
  object id within a lineage and by an explicit map across lineages.
- `logicxkit logic diff` — project-to-project and project-to-strip-library drift.
- `logicxkit logic image` / `ocr` — extract and OCR the auto-saved WindowImage via Apple Vision.
- `logicxkit au` — Audio Unit preset and state decode: FabFilter `.ffp` and `.aupreset`, Waves
  XPst, TR5 chain XML, sonible protobuf field walk, and the third-party states embedded in
  `.cst` strips and `.logicx` projects.
- Headless AU host (`auprobe.swift`) — loads an installed plugin's state and dumps every
  parameter with real names and UI-formatted values.
- `logicxkit logic capabilities` — what each command is trusted for, generated from
  `logic/_capabilities.py`.
- `logicxkit --version` (`-V`) prints the installed version.
- Write gate (`logic/services/integrity.py`): every project write is held against its input and
  refused on any regression; a refused run discards the copy.
- A write by a command whose capability level is `CLAIMED`, `DERIVED` or `BROKEN` prints a
  one-line notice naming that level (`LOGICXKIT_NO_NOTICE=1` silences it).
- `logic transplant` refuses a clone that overruns the channel's slot key range or crosses a
  record class version; `--force` overrides.
- `logic build` and `logic pst` refuse to write into Logic's own library unless `--install` is
  passed.
- Strip specs take `output_root`, which moves where built strips land without moving where
  their sources are read from.
- CI on a macOS runner; `v*` tags build an sdist + wheel, check the wheel carries the Swift
  helpers and no reference material, and publish to PyPI through a trusted publisher gated on
  reviewer approval.
