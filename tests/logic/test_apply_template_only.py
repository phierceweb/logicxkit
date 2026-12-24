"""A template run kept to named rows: one of them is moved once when the rest of the order stays as it is, and
inputs are made only up to the ones those rows take."""

import unittest

import _goldens
from _cli import count, data, owner

from logicxkit.logic.orchestrators.apply_template import apply_template, plan
from logicxkit.logic.services.arrange.inputs_create import ensure_inputs, mono_inputs
from logicxkit.logic.services.arrange.reorder import move_track
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import input_labels
from logicxkit.logic.services.mixer.routing import set_input

FLAT = "tracks-three-audio-logic"


@_goldens.needs(FLAT)
class OnlyTest(unittest.TestCase):
    def setUp(self):
        self.template, self.count = data(FLAT), count(FLAT)
        self.ids = {r["name"]: r["object_id"] for r in read_tracks(self.template, self.count)}

    def applied(self, session: bytes, *names: str, template: bytes | None = None) -> tuple[bytes, list]:
        out, ops, added = apply_template(template or self.template, session, template_count=self.count,
                                         session_count=self.count, only={self.ids[n] for n in names})
        self.assertEqual(added, 0)
        return out, ops

    def order(self, project: bytes) -> str:
        return "".join(r["name"][-1] for r in read_tracks(project, self.count) if r["name"].startswith("Audio"))

    def ordered(self, order: str) -> bytes:
        out = self.template
        for before, name in zip(order, order[1:], strict=False):
            out = move_track(out, self.ids[f"Audio {name}"], after=self.ids[f"Audio {before}"], track_count=self.count)
        self.assertEqual(self.order(out), order)
        return out

    def test_a_named_row_is_moved_once_below_its_template_neighbour(self):
        for start, named, end, moved in (("321", "2", "312", ["2"]), ("321", "3", "231", ["3"]), ("321", "1", "321", []),
                                         ("312", "2", "312", []), ("231", "23", "123", ["2", "3"]), ("321", "123", "123", ["2", "3"])):
            with self.subTest(start, named=named):
                out, ops = self.applied(self.ordered(start), *(f"Audio {n}" for n in named))
                self.assertEqual([(op.kind, op.target[6], op.status) for op in ops], [("order", n, "done") for n in moved])
                self.assertEqual(self.order(out), end)

    def test_a_plan_names_every_row_the_run_moves(self):
        """Row 3 is right below row 2 as it stands, and is left behind when row 2 is moved."""
        ops = plan(self.template, self.ordered("231"), template_count=self.count, session_count=self.count,
                   only={self.ids["Audio 2"], self.ids["Audio 3"]})
        self.assertEqual([(op.kind, op.target[6], op.status) for op in ops], [("order", "2", "planned"), ("order", "3", "planned")])

    def test_inputs_are_made_only_for_a_named_row_that_takes_one(self):
        top = mono_inputs(self.template)[-1][0]
        template = ensure_inputs(self.template, top + 2)
        for name, number in (("Audio 2", top + 1), ("Audio 3", top + 2)):
            template = set_input(template, owner(template, name), owner(template, f"Input {number}"))
        for named, made, said in ((("Audio 1",), 0, None), (("Audio 1", "Audio 2"), 1, f"Input {top + 1} made"),
                                  (("Audio 3",), 2, f"Input {top + 1}-{top + 2} made")):
            with self.subTest(named):
                out, ops = self.applied(self.template, *named, template=template)
                self.assertEqual(mono_inputs(out)[-1][0], top + made)
                self.assertEqual([op.detail for op in ops if op.target == "session"], [said] if said else [])
                took = {name: input_labels(out)[owner(out, name)] for name in ("Audio 2", "Audio 3")}
                self.assertEqual([took["Audio 2"] == f"Input {top + 1}", took["Audio 3"] == f"Input {top + 2}"],
                                 ["Audio 2" in named, "Audio 3" in named])

    def test_inputs_are_made_for_the_template_row_a_map_pairs_the_named_one_with(self):
        top = mono_inputs(self.template)[-1][0]
        template = ensure_inputs(self.template, top + 1)
        template = set_input(template, owner(template, "Audio 3"), owner(template, f"Input {top + 1}"))
        for named, made in (("Audio 1", 1), ("Audio 2", 0)):
            with self.subTest(named):
                out, _ops, _added = apply_template(template, self.template, template_count=self.count, session_count=self.count,
                                                   only={self.ids[named]}, forced={"Audio 1 (Audio 1)": "Audio 3 (Audio 3)"})
                self.assertEqual(mono_inputs(out)[-1][0], top + made)
                self.assertEqual(input_labels(out)[owner(out, "Audio 2")], "Input 1")
                took = next(r["owner"] for r in read_tracks(out, self.count) if r["object_id"] == self.ids["Audio 1"])
                self.assertEqual(input_labels(out)[took], f"Input {top + 1}" if made else "Input 1")

    def test_no_input_is_made_for_a_template_row_the_map_leaves_out(self):
        top = mono_inputs(self.template)[-1][0]
        template = ensure_inputs(self.template, top + 1)
        template = set_input(template, owner(template, "Audio 1"), owner(template, f"Input {top + 1}"))
        for left_out, made in ((set(), 1), ({"Audio 1 (Audio 1)"}, 0)):
            with self.subTest(left_out=left_out):
                out, _ops, _added = apply_template(template, self.template, template_count=self.count, session_count=self.count,
                                                   only={self.ids["Audio 1"]}, excluded=left_out)
                self.assertEqual(mono_inputs(out)[-1][0], top + made)

    def test_no_input_is_made_when_the_song_has_the_one_a_named_row_takes(self):
        top = mono_inputs(self.template)[-1][0]
        template = ensure_inputs(self.template, top + 1)
        template = set_input(template, owner(template, "Audio 2"), owner(template, f"Input {top + 1}"))
        for has in (top + 1, top + 3):
            with self.subTest(has=has):
                out, ops = self.applied(ensure_inputs(self.template, has), "Audio 2", template=template)
                self.assertEqual(mono_inputs(out)[-1][0], has)
                self.assertEqual([op.target[:7] for op in ops], ["Audio 2"])
                self.assertEqual(input_labels(out)[owner(out, "Audio 2")], f"Input {top + 1}")


if __name__ == "__main__":
    unittest.main()
