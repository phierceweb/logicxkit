"""The CHANGELOG's sentence on a third send, held word for word beside its rule. A third send in a project whose slots
start at key 2 moves the base to 4 (`slotkeys.rebase`): the keys, the channel records'
`+28` and the count record's `+60`, which Logic's own saves with one, two and three sends hold at 2, 3 and 4
(`send-bus-1-logic`, `send-two-base-3-logic`, `send-three-base-4-logic`). Run through every command that reaches it."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import data, run, written
from test_send_base_lowered import count_base, slots, with_count_base

from logicxkit.logic.services.mixer import slotkeys
from logicxkit.logic.services.mixer.mixer import is_channel_count
from logicxkit.logic.services.mixer.slotkeys import COUNT_BASE_AT, channel_bases, rebase
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.stream.stream import HEADER, project_records

FLAT_13, FLAT_12 = "tracks-two-audio-13-0-logic", "tracks-three-audio-logic"
ROOT = Path(__file__).resolve().parents[2]
SENTENCE = ("A third send that moves a project's plug-in slots from key 2 to key 4 (`send`, `apply-template`, `migrate`) also sets "
            "the channel-count record's copy of that key.")
THREE_SENDS = {"send-bus-1-logic": 2, "send-two-base-3-logic": 3, "send-three-base-4-logic": 4}


def bases(d: bytes) -> tuple[int, list[int], int]:
    """Where the slots start, by the slots, by the channel records and by the count record."""
    return slot_index_base(d), sorted(channel_bases(d)), count_base(d)


def count(d: bytes) -> bytes:
    (record,) = [r.raw for r in project_records(d) if is_channel_count(r)]
    return record


@_goldens.needs(FLAT_13, FLAT_12, *THREE_SENDS)
class BaseAfterAThirdSendTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.runs = Path(tmp.name), 0

    def write(self, command: str, project, *argv) -> Path:
        self.runs += 1
        return written(self, command, project, *argv, out=self.root / str(self.runs))

    def song(self, key: str, sends: int, channel: str = "Audio 1") -> Path:
        """``key`` with a plug-in and that many sends on ``channel``."""
        made = self.write("add-plugin", key, "--plugin", "Channel EQ", "--channel", channel)
        for bus in range(1, sends + 1):
            made = self.write("send", made, "--add", f"{channel}=Bus {bus}")
        return made

    def template_runs(self, template: Path, song: Path, *argv) -> dict[str, Path]:
        """What `apply-template` and `migrate` make of the song."""
        self.runs += 1
        out, name = self.root / str(self.runs), f"CLAUDE migrated - {song.name}"
        code, text = run("migrate", song, "--template", template, *argv, "--out", out)
        self.assertEqual(code, 0, text)
        return {"apply-template": self.applied(template, song, *argv), "migrate": out / name}

    def applied(self, template: Path, song: Path, *argv) -> Path:
        self.runs += 1
        return written(self, "apply-template", template, song, *argv, out=self.root / str(self.runs), copied=song)

    def test_the_sentence_stands_in_the_changelog(self):
        self.assertIn(SENTENCE, " ".join((ROOT / "CHANGELOG.md").read_text().split()))

    def test_logics_own_saves_hold_the_base_in_all_three_places(self):
        self.assertEqual({key: bases(data(key)) for key in THREE_SENDS}, {key: (n, [n], n) for key, n in THREE_SENDS.items()})

    def test_every_command_that_gives_a_channel_its_third_send(self):
        for key in (FLAT_13, FLAT_12):
            plain, two, three = (self.song(key, n) for n in (0, 2, 3))
            self.assertEqual([bases(data(b)) for b in (plain, two)], [(2, [2], 2)] * 2)
            for command, made in {"send --add": three, "send --copy": self.write("send", plain, "--from", three, "--copy", "Audio 1"),
                                  **self.template_runs(three, plain)}.items():
                with self.subTest(command, project=key):
                    self.assertEqual((bases(data(made)), slots(data(made))), ((4, [4], 4), [(k + 2, i) for k, i in slots(data(plain))]))

    def test_a_song_whose_third_send_already_sits_on_a_slots_key(self):
        """As a song an earlier Logic saved: `apply-template` and `migrate` move it before they change anything."""
        for key in (FLAT_13, FLAT_12):
            plain = self.song(key, 0)
            with mock.patch.object(slotkeys, "needs_rebase", return_value=False):
                met = self.song(key, 3)
            self.assertEqual(bases(data(met)), (2, [2], 2))
            for command, made in self.template_runs(plain, met, "--skip", "sends").items():
                with self.subTest(command, project=key):
                    self.assertEqual((bases(data(made)), slots(data(made))), ((4, [4], 4), [(k + 2, i) for k, i in slots(data(plain))]))

    def test_nothing_else_of_the_count_record_moves_and_one_off_the_base_is_left(self):
        before = data(self.song(FLAT_13, 2))
        for held, want in ((2, 4), (3, 3)):
            was, now = (count(d) for d in (with_count_base(before, held), rebase(with_count_base(before, held))[0]))
            self.assertEqual([(i, b) for i, (a, b) in enumerate(zip(was, now, strict=True)) if a != b],
                             [(HEADER + COUNT_BASE_AT, want)] if held != want else [])


if __name__ == "__main__":
    unittest.main()
