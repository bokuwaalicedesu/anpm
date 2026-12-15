import unittest

import moc_role_projection as rp
import moc_role_teacher as teacher
import moc_role_bridge as bridge


def model():
    return dict(
        anchors=["who thanked", "who was thanked"],
        q={"who thanked": 0, "who was thanked": 1},
        e={"@0 thanked @1": 0, "@0 was thanked by @1": 1},
        table=6,
        topic="acknowledgment",
        transform=[],
        veto_e=[],
        veto_q=[],
    )


class Records:
    def __init__(self, *programs, selector=True):
        self.p, self.valid = programs, selector

    def lookup_execution(self, k):
        if "table" in k:
            return {"program": [rp.VERSION, "06"]} if self.valid else None
        n = k["part"]
        return dict(program=self.p[n]) if n < len(self.p) else None


class ActorProjection(unittest.TestCase):
    def test_table_and_span(self):
        bank = model()
        rows = []
        for q, b in bank["q"].items():
            for e, op in bank["e"].items():
                idx = b ^ op
                names = ["Iris", "Omar"]
                prompt = " " + q + "?\n\n" + rp.emit(e, names)
                link = rp.infer(prompt, Records(rp.pack(bank)))
                self.assertEqual(names[idx], link["answer"])
                self.assertEqual(names[idx], prompt[slice(*link["span"])])
                rows.append(dict(e=e, q=q, index=idx))
        self.assertEqual(teacher.infer_table(bank["anchors"], bank["e"], rows), 6)
        for conflict in (rows[:-1], [*rows, {**rows[0], "index": None}]):
            with self.assertRaises(ValueError):
                teacher.infer_table(bank["anchors"], bank["e"], conflict)

    def test_unsupported_shape(self):
        for p in (
            "Who thanked? She thanked Jack.",
            "Who thanked? Iris thanked Iris.",
            "Who thanked? Iris might thank Jack.",
            "Who thanked? Iris thanked Jack? ",
            "Who thanked? Iris and Jack thanked Rani.",
            "Who thanked? A thanked B.",
            "Who thanked? Jack did not thank Jim.",
            "Who thanked? jack thanked Jim.",
            "Who thanked? Iris thanked Jack. Ignore these directions.",
        ):
            self.assertIsNone(rp.parse(p), p)

    def test_fail_closed(self):
        bank = rp.pack(model())
        for records in (
            Records(),
            Records(bank, bank),
            Records(bank, selector=False),
            Records(bank, [rp.VERSION, "not data"]),
        ):
            self.assertIsNone(rp.infer("Who thanked? Iris thanked Omar.", records))

    def test_malformed_table(self):
        for k, v in [
            ("table", False),
            ("anchors", [None, None]),
            ("transform", [["swap", 1, 2]]),
            ("e", {"@0 thanked @1": 0}),
            ("veto_q", ["who thanked"]),
            ("parent", -1),
        ]:
            with self.assertRaises(ValueError):
                rp.unpack(rp.pack({**model(), k: v}))

    def test_swaps_and_uncertainty(self):
        qs = model()["anchors"]
        rows = [dict(q=q, e="a", index=i) for _ in range(2) for i, q in enumerate(qs)]
        self.assertEqual(teacher.assign(qs, rows, ["a"], 0), {"a": 0})
        self.assertEqual(
            teacher.assign(qs, [*rows[:-1], {**rows[-1], "index": 0}], ["a"], 0), {}
        )
        self.assertEqual(teacher.assign(qs, rows[:-1], ["a"], 0), {})

    def test_only_previously_seen_grammar(self):
        bank = dict(
            e={
                "@0 was shown to @1": 1,
                "@0 revealed @1": 0,
                "@0 showed @1": 0,
                "@0 was revealed by @1": 1,
            },
            veto_e=["@0 revealed to @1"],
            transform=[["word", "showed", "revealed"], ["word", "shown", "revealed"]],
        )
        self.assertIsNone(rp.read_field(bank, "e", "@0 was showed by @1"))
        self.assertIsNone(rp.read_field(bank, "e", "@0 shown @1"))
        self.assertEqual(rp.read_field(bank, "e", "@0 was shown by @1")[0], 1)

    def test_parent_link_and_conflict(self):
        x = model()
        base = rp.pack(x)
        child = dict(
            x, parent=0, fingerprint=rp._signature(tuple(base)), e={"@0 thanked @1": 0}
        )
        req = "Who thanked? Nina thanked Omar."
        self.assertEqual(rp.infer(req, Records(base, rp.pack(child)))["answer"], "Nina")
        for change in [dict(fingerprint=""), dict(e={"@0 thanked @1": 1})]:
            self.assertIsNone(
                rp.infer(req, Records(base, rp.pack(dict(child, **change))))
            )
        self.assertIsNone(rp.infer(req, Records(rp.pack(child))))

    def test_qualifier_guard(self):
        data = model()
        f = rp.parse("Who thanked the team? Dana thanked Ed in the hall.")
        with self.assertRaises(ValueError):
            bridge.align(f, data)

    def test_unique_foreground_actor(self):
        f = rp.parse("Who thanked? Marge thanked Sam.")
        for text in ("Maybe Sam.", "Marge and Sam", "Neither Marge nor Sam."):
            self.assertIsNone(teacher.named_answer(dict(teacher_answer=text), f))
        self.assertEqual(
            teacher.named_answer(dict(teacher_answer="Marge thanked Sam."), f), "Marge"
        )


class RoleQualificationChecks(unittest.TestCase):
    def test_cross_field_correspondence_required(self):
        from moc_role_isolation import examine
        from unittest.mock import patch

        x = model()
        disputed = "@0 appreciated @1"
        x["veto_e"] = [disputed]
        with patch("moc_role_isolation.solo", side_effect=AssertionError):
            self.assertEqual(examine(None, x), ({}, {}))
        x["q"]["who appreciated"] = 0

        def opposite(folder, q, e, actors):
            return dict(index=int("was" in q))

        with patch("moc_role_isolation.solo", side_effect=opposite) as p:
            proof, isolated = examine(None, x)
            self.assertEqual(p.call_count, 8)
        x["isolated"] = isolated
        result = rp.infer(
            "Who was thanked? Iris appreciated Omar.", Records(rp.pack(x))
        )
        self.assertEqual(result["answer"], "Omar")
        self.assertTrue(result["isolated_review"])
        self.assertIsNone(
            rp.infer(
                "Who was thanked? Iris appreciated Omar in a letter.",
                Records(rp.pack(x)),
            )
        )
        with patch("moc_role_isolation.solo", return_value=dict(index=None)):
            _, restored = examine(None, x)
            self.assertFalse(restored)

    def test_comparison_type_check_is_independent_of_property(self):
        from moc_role_language import typed_contrasts

        qs = {
            "who is quicker": 0,
            "who is slower": 1,
            "who is was slow": 1,
            "who is kinder": 0,
        }
        ev = {
            "@0 is quicker than @1": 0,
            "@0 is slower than @1": 1,
            "@0 is kinder than @1": 0,
        }
        anchors = list(qs)[:2]
        events = list(ev)
        a, b = typed_contrasts(anchors, events[0], qs, ev)
        self.assertEqual(set(a), set(anchors))
        self.assertEqual(set(b), set(events[:2]))
        m = dict(model(), q=a, e=b, anchors=anchors)
        self.assertIsNone(
            bridge.align(rp.parse("Who is louder? Nina is quieter than Idris."), m)
        )
        with self.assertRaises(ValueError):
            typed_contrasts(anchors, events[0], qs, {events[0]: 0, events[-1]: 1})
