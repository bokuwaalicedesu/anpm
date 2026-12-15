import unittest
from moc_event_scope import (
    evaluate,
    parse_training,
    pack,
    unpack,
    key,
    select_key,
    SELECTOR,
    infer,
    VERSION,
)

MODEL = dict(
    topic="placements",
    q={
        "who won the race": [1, "event"],
        "who placed first": [1, "event"],
        "who came second": [2, "event"],
        "who won the final": [1, "final"],
        "who won the heat": [1, "qualifying"],
        "who came second in the final": [2, "final"],
    },
    scopes={
        "in the race": "event",
        "in a heat": "qualifying",
        "in qualifying": "qualifying",
        "in the heat": "qualifying",
        "in the final": "final",
    },
    pred={"finished first": 1, "came second": 2},
    joins=["who placed first", "who came second"],
)


class ScopedResults(unittest.TestCase):
    def test_inverse_questions_order_and_offsets(self):
        s = "Will came second and Iris finished first."
        for prompt in [
            "Who placed first?\n" + s,
            s + " Who placed first?",
            s + "\nWho placed first?",
        ]:
            a = evaluate(prompt, MODEL)
            self.assertEqual(a["value"], "Iris")
            self.assertEqual(prompt[slice(*a["selected_span"])], "Iris")
            for f in a["facts"]:
                self.assertEqual(f["actor"], prompt[slice(*f["span"])])
        self.assertEqual(evaluate("Who came second? " + s, MODEL)["value"], "Will")
        self.assertEqual(
            parse_training(s + " Who placed first?")["actors"], ["Will", "Iris"]
        )

    def test_grounded_unknown_final(self):
        base = "In qualifying, Iris finished first and Will came second."
        for q in ("Who won the final?", "Who won the race?"):
            result = evaluate(q + " " + base, MODEL)
            self.assertEqual(result["outcome"], "scope_only")
            self.assertIsNone(result["selected_span"])
            self.assertIn("Iris placed first and Will placed second", result["answer"])
        self.assertEqual(
            evaluate("Who placed first in qualifying? " + base, MODEL)["value"], "Iris"
        )
        result = evaluate(
            "Who won the final? Iris finished first and Will came second in qualifying.",
            MODEL,
        )
        self.assertIn("Will placed second", result["answer"])
        self.assertNotIn("Iris", result["answer"])

    def test_two_rounds_and_different_winners(self):
        text = "In qualifying, Iris finished first and Will came second. In the final, Will finished first and Iris came second."
        for q, person in [
            ("Who won the final?", "Will"),
            ("Who won the race?", "Will"),
            ("Who won the heat?", "Iris"),
        ]:
            self.assertEqual(evaluate(text + " " + q, MODEL)["value"], person)
        q = "Who won the final? Iris came second in qualifying and Will finished first in the final."
        self.assertEqual(evaluate(q, MODEL)["value"], "Will")

    def test_rejects_dubious_results(self):
        q = "Who won the final? "
        for b in (
            "Iris finished first and Will came second.",
            "In the final, Iris finished first and Will finished first.",
            "In the final, Iris finished first and Iris came second.",
            "In the final, Iris might have finished first and Will came second.",
            "In the final, Iris finished first and she came second.",
            "In qualifying, Iris finished first in the final and Will came second.",
            "In the final, Iris finished first in one race and Will came second in a different race.",
            "In the final, Someone finished first and Will came second.",
        ):
            self.assertIsNone(evaluate(q + b, MODEL), b)
        self.assertIsNone(
            evaluate(
                "Who won the heat? Iris finished first in a heat and Will came second in a heat.",
                MODEL,
            )
        )

    def test_shared_suffix_and_independent_sentences(self):
        p = "Iris finished first and Will came second, both in qualifying — Who won the heat?"
        result = evaluate(p, MODEL)
        self.assertEqual(result["value"], "Iris")
        self.assertEqual(
            [f["scope"] for f in result["facts"]], ["qualifying", "qualifying"]
        )
        self.assertIsNone(
            evaluate("Who won the race? Iris finished first. Will came second.", MODEL)
        )

    def test_checkpoint_validation(self):
        self.assertEqual(unpack(pack(MODEL)), MODEL)
        for fields in (
            dict(q={"who won": [True, "event"]}),
            dict(pred={"took part": 0}),
            dict(scopes={"once": "event"}),
            dict(joins=["who won the final"]),
        ):
            with self.assertRaises(ValueError):
                pack({**MODEL, **fields})
        with self.assertRaises(ValueError):
            unpack([VERSION, "bad"])

        class Store:
            def lookup_execution(self, k):
                if k == key():
                    return {"program": pack(MODEL)}
                if k == select_key():
                    return {"program": list(SELECTOR[:-1])}

        self.assertIsNone(
            infer("Who won the race? Ivy finished first and Will came second.", Store())
        )
