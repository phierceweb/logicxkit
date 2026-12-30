"""The sentences `docs/commands.md` and the CHANGELOG state for a strip reference the template's channel lacks, held word
for word beside their rule, written from the sentences alone: cleared where the channel holds the template's chain after
the run and held another before it, kept everywhere else, with a line saying it stays. The rule is run through
`apply-template` and `migrate` over audio, instrument and output channels; chains that are replaced, removed, put where
there was none, the same in both, or skipped by request while the channel's width changes under them; a track the run
does not name; and templates whose channel names another strip."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import count, data, owner, run, source

from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.chains import channel_references
from logicxkit.logic.services.mixer.plugins import plugin_identity
from logicxkit.logic.services.mixer.transplant import channel_slots, copy_reference
from logicxkit.logic.services.stream.stream import HEADER

NAMED, NAMED_13 = "strip-reference-library-logic", "strip-reference-library-13-0-logic"   # Logic's own, on Audio 1
MOD, FX = "stockfx-mod-defaults-13-0", "instrument-fx-chromaglow-logic-13-0-1"                    # given Logic's record here
DIST = "stockfx-dist-defaults-13-0"               # MOD's chains on Audio 1 and the output, another on Audio 2
SESSIONS = {NAMED: (), NAMED_13: (), MOD: ("Audio 1", "Audio 2", "Output 1-2"), FX: ("Inst 1", "Audio 1", "Audio 2")}
TEMPLATES = ("strip-reference-reset-logic", DIST, "tracks-instrument-logic", "inserts-native-all-logic",
             "retrack-map-ours-resave-13-0-logic")
KEPT = "Alternatives/000/ProjectData"
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (("docs/commands.md",
              "A strip reference the template's channel lacks is cleared where the run replaces that channel's chain; "
              "where the chain stays, so does the reference, and the op says so."),
             ("CHANGELOG.md",
              "`apply-template` and `migrate` clear a strip reference the template's channel lacks where the run "
              "replaces that channel's chain."))


def held(project: bytes, rows: int) -> dict[int, tuple]:
    """Each track by its object: the name and channel its line is printed under, the plug-ins of its chain in order (a
    channel's width is stamped into each, so not their bytes) and its strip reference."""
    references = channel_references(project)
    return {r["object_id"]: (f"{r['name']} ({r['label']})",
                             [plugin_identity(s.raw[HEADER:]) for s in channel_slots(project, r["owner"])],
                             references.get(r["owner"])) for r in read_tracks(project, rows) if r["owner"] is not None}


@_goldens.needs(*SESSIONS, *TEMPLATES)
class ReferenceTheTemplateLacksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sessions = {}
        for key, labels in SESSIONS.items():
            bundle = self.root / key / f"{key}.logicx"
            shutil.copytree(source(key), bundle)
            project = data(key)
            for label in labels:
                project = copy_reference(data(NAMED), project, src_owner=owner(data(NAMED), "Audio 1"),
                                         dst_owner=owner(project, label))
            (bundle / KEPT).write_bytes(project)
            self.sessions[key] = bundle

    def runs(self, template: str, session: str, *rest):
        """The two commands' output and the copy each wrote, every one of them read back."""
        bundle = self.sessions[session]
        for command, line in (("apply-template", ("apply-template", source(template), bundle)),
                              ("migrate", ("migrate", "--template", source(template), bundle))):
            out = self.root / "out"
            code, text = run(*line, *rest, "--out", out)
            self.assertEqual(code, 0, text)
            wrote = next(out.glob("*.logicx"))
            yield command, text, held(data(wrote), count(wrote))
            shutil.rmtree(out, ignore_errors=True)

    def test_the_sentences_are_the_ones_the_rule_is_for(self):
        for name, sentence in SENTENCES:
            with self.subTest(name):
                self.assertIn(sentence, re.sub(r"\s+", " ", (ROOT / name).read_text()))

    def hold(self, template: str, session: str, *rest, seen: set) -> None:
        """The rule over every track of one pair, through both commands."""
        lacks = {key: chain for key, (_n, chain, name) in held(data(template), count(template)).items() if name is None}
        before = held(data(self.sessions[session]), count(session))
        for command, text, after in self.runs(template, session, *rest):
            for track, (shown, chain, reference) in before.items():
                if track not in lacks or reference is None:
                    continue
                _renamed, now, left = after[track]
                replaced = now == lacks[track] != chain
                with self.subTest(command, template=template, session=session, rest=rest, track=shown):
                    said = [ln for ln in text.splitlines() if ln.split()[:1] == ["refs"] and f" {shown} " in ln]
                    self.assertEqual(left, None if replaced else reference, text)
                    self.assertEqual({("it stays" in ln, reference in ln) for ln in said}, {(not replaced, True)}, text)
                    seen.add((shown.split("(")[1].split()[0], bool(chain), bool(now), replaced))

    def test_every_kind_of_channel_and_chain(self):
        seen: set = set()
        for template in TEMPLATES:
            for session in SESSIONS:
                self.hold(template, session, seen=seen)
        # (channel, a chain before, one after, replaced by the run): another one, removed, new, none in either, the same
        self.assertLessEqual({("Audio", True, True, True), ("Audio", True, False, True), ("Audio", False, True, True),
                              ("Audio", False, False, False), ("Inst", True, True, True), ("Output", True, True, False),
                              ("Output", True, False, True)}, seen, sorted(seen))

    def test_a_chain_the_run_is_told_to_leave_keeps_its_reference(self):
        seen: set = set()
        for session in SESSIONS:
            self.hold(DIST, session, "--skip", "chains", seen=seen)
        self.assertEqual({replaced for *_kind, replaced in seen}, {False})

    def test_a_reference_the_run_is_told_to_leave_stays(self):
        for command, text, after in self.runs(DIST, MOD, "--skip", "refs"):
            with self.subTest(command):
                before = held(data(self.sessions[MOD]), count(MOD))
                self.assertEqual([r for _n, _c, r in after.values()], [r for _n, _c, r in before.values()], text)

    def test_only_the_named_track_loses_its_reference(self):
        for named in ("Audio 1", "Audio 2"):                   # the template puts a chain on both
            for command, text, after in self.runs(DIST, FX, "--track", named):
                with self.subTest(command, named=named):
                    self.assertEqual([shown for shown, _c, name in after.values() if name],
                                     [f"{n} ({n})" for n in ("Audio 1", "Inst 1", "Audio 2") if n != named], text)

    def test_the_plan_says_which_go_and_which_stay(self):
        template = source(DIST)
        for line in (("apply-template", template, self.sessions[MOD]), ("migrate", "--template", template, self.sessions[MOD])):
            with self.subTest(line[0]):
                code, text = run(*line, "--plan")
                self.assertEqual(code, 0, text)
                said = [" ".join(ln.replace("[done]", "").split()) for ln in text.splitlines() if ln.split()[:1] == ["refs"]]
                stays = "(it stays: the run does not replace this channel's chain) [refused]"
                self.assertEqual(said, [f"refs Audio 1 (Audio 1) CLAUDE Verify.cst -> none {stays}",
                                        "refs Audio 2 (Audio 2) CLAUDE Verify.cst -> none",
                                        f"refs Stereo Out (Output 1-2) CLAUDE Verify.cst -> none {stays}"])


if __name__ == "__main__":
    unittest.main()
