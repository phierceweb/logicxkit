"""`widen_channels` and an audio channel's input: a channel made stereo over `Input N` takes the pair that starts
there, one made mono over a pair its first input, as Logic's channel-mode button does; where the project holds no
such input channel the channel is left with none, which is what Logic's save makes of a single input on a stereo
channel. An aux keeps its bus."""

import unittest

import _goldens
from _records import chan, proj, uuid
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._width import input_changes
from logicxkit.logic.services.mixer.binding import NO_ROUTE, channels, input_labels
from logicxkit.logic.services.mixer.channel_width import widen_channels
from logicxkit.logic.services.mixer.mixer import CHANNEL_FMT_AT
from logicxkit.logic.services.mixer.routing import set_input
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logicx import project_data

TWO = "tracks-two-audio-logic"                 # Audio 1 and Audio 2 on Input 1, Audio 3 with no input
AUX = "send-two-base-3-logic"                  # Aux 1 fed by Bus 1


def fed(data: bytes, label: str) -> tuple[bool, str | None, int]:
    """(stereo input, the input's label, the input index word) of the channel."""
    c = channels(data)[owner_by_label(data, label)]
    return c.stereo_input, input_labels(data)[c.owner], c.words[1]


@_goldens.needs(TWO, AUX)
class InputFollowsWidthTest(unittest.TestCase):
    def setUp(self):
        self.data = project_data(_goldens.path(TWO))
        self.audio_1 = owner_by_label(self.data, "Audio 1")

    def test_stereo_takes_the_pair_and_mono_gives_the_input_back(self):
        stereo, changed = widen_channels(self.data, {self.audio_1: STEREO})
        self.assertEqual((fed(self.data, "Audio 1"), fed(stereo, "Audio 1"), changed), ((False, "Input 1", 0), (True, "Input 1-2", 0), [self.audio_1]))
        mono, _ = widen_channels(stereo, {self.audio_1: MONO})
        self.assertEqual(mono, self.data)

    def test_a_pairs_second_input_is_dropped(self):
        """No Input 2-3 channel exists; what Logic's button makes of Input 2 is not measured."""
        second = set_input(self.data, self.audio_1, owner_by_label(self.data, "Input 2"))
        stereo, _ = widen_channels(second, {self.audio_1: STEREO})
        self.assertEqual((fed(second, "Audio 1"), fed(stereo, "Audio 1")), ((False, "Input 2", 1), (True, None, NO_ROUTE)))

    def test_a_channel_with_no_input_and_another_channel_stay_as_they_are(self):
        other = owner_by_label(self.data, "Audio 3")
        stereo, _ = widen_channels(self.data, {other: STEREO})
        self.assertEqual((fed(stereo, "Audio 3"), fed(stereo, "Audio 1")), ((True, None, NO_ROUTE), (False, "Input 1", 0)))

    def test_an_aux_keeps_its_bus(self):
        data = project_data(_goldens.path(AUX))
        before = fed(data, "Aux 1")
        stereo, _ = widen_channels(data, {owner_by_label(data, "Aux 1"): STEREO if not before[0] else MONO})
        self.assertEqual((before[1], fed(stereo, "Aux 1")[1]), ("Bus 1", "Bus 1"))


@_goldens.needs(TWO)
class CommandSaysSoTest(unittest.TestCase):
    def test_the_command_names_an_input_it_moved_or_dropped(self):
        import tempfile
        from _cli import run
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run("width", _goldens.path(TWO), "--stereo", "Audio 1", "--out", tmp)
        self.assertEqual(code, 0, text)
        self.assertIn("Audio 1: input Input 1 -> Input 1-2", text)
        data = project_data(_goldens.path(TWO))
        second = set_input(data, owner_by_label(data, "Audio 1"), owner_by_label(data, "Input 2"))
        self.assertEqual(input_changes(second, widen_channels(second, {owner_by_label(data, "Audio 1"): STEREO})[0]),
                         ["Audio 1: input Input 2 -> none (this project has no Input 2-3)"])


class NoSuchInputTest(unittest.TestCase):
    def project(self, *inputs: str) -> bytes:
        audio = bytearray(chan(0, "Audio 1", uuid=uuid(10), source=uuid(20), stereo_input=False))
        audio[HEADER + CHANNEL_FMT_AT] = MONO                     # the fixture's channel count is 2
        records = [bytes(audio)]
        records += [chan(1 + i, label, uuid=uuid(20 + i)) for i, label in enumerate(inputs)]
        return proj(*records)

    def test_a_project_without_the_pair_leaves_the_channel_with_no_input(self):
        data = self.project("Input 1")
        stereo, _ = widen_channels(data, {0: STEREO})
        self.assertEqual((input_labels(data)[0], input_labels(stereo)[0], channels(stereo)[0].stereo_input), ("Input 1", None, True))

    def test_an_aux_on_an_input_pair_keeps_it_when_made_mono(self):
        """An aux's input is not an audio track's: what the button makes of it is not measured."""
        data = proj(chan(0, "Aux 1", uuid=uuid(10), source=uuid(21), stereo_input=True),
                    chan(1, "Input 1", uuid=uuid(20)), chan(2, "Input 1-2", uuid=uuid(21)))
        mono, changed = widen_channels(data, {0: MONO})
        self.assertEqual((changed, input_labels(data)[0], input_labels(mono)[0]), ([0], "Input 1-2", "Input 1-2"))

    def test_a_project_with_the_pair_takes_it(self):
        stereo, _ = widen_channels(self.project("Input 1", "Input 1-2"), {0: STEREO})
        self.assertEqual(input_labels(stereo)[0], "Input 1-2")


if __name__ == "__main__":
    unittest.main()
