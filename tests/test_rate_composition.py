"""Test the boundaries and dependencies of the packed rate-clause certificate."""

import copy
import unittest
import moc_rate_composition as c
from moc_context_links import contract_id


class Fixture:
    def __init__(self, rows):
        self.entries = {}
        for row in rows:
            program = [c.INPUT_POLICY, row["code"], row["unit"], *row["names"]]
            self.entries[row["source"]] = dict(program=program)
            graph_id = contract_id(c.graph(bytes.fromhex(row["code"])))
            self.entries[graph_id] = dict(program=[c.INPUT_POLICY, row["code"]])

    def lookup_execution_id(self, digest):
        return self.entries.get(digest)

    def lookup_execution(self, context):
        return self.lookup_execution_id(contract_id(context))


class RateComposition(unittest.TestCase):
    def setUp(self):
        rows = []
        for i, code in enumerate([c.POSTFIX[0], c.POSTFIX[1], c.POSTFIX[0]]):
            rows.append(
                dict(
                    source=str(i) * 64,
                    code=code,
                    unit="chip",
                    duration="cycle",
                    basis="chip per cycle",
                    names=["red", "blue", "cycles"],
                    claim=[
                        "Together at {0} and {1}",
                        "At odds at {0} and {1}",
                        "In parallel at {0} and {1}",
                    ][i],
                    goal="What do they contribute over {2}?"
                    if i < 2
                    else "What can we get from them in {2}?",
                )
            )
        self.rows = rows
        self.store = Fixture(rows)
        self.text = "Together at 6 chips per cycle and 2 chips per cycle. What can we get from them in 5 cycles?"
        self.data = c.pieces(self.text)

    def test_storage_and_unsupported_codes(self):
        rows = self.rows
        data = c.encode([rows])
        self.assertEqual(c.decode(data), [rows])
        for bad in (data[:-3], data + "hello", "x" * 400001, ""):
            with self.assertRaises(ValueError):
                c.decode(bad)
        rows[0]["code"] = "0001210222"
        self.assertFalse(c.validate(rows))

    def test_no_actor_specific_goal_or_label_collision(self):
        rows = self.rows
        for question in [
            "Does Red earn more than they earn over {2}?",
            "What do they buy after the first machine stops at {2}?",
            "How many chips can they buy after {2}?",
            "How many cycles can they complete in {2}?",
        ]:
            other = copy.deepcopy(rows)
            other[2]["goal"] = question
            self.assertFalse(c.validate(other), question)
        rows[2]["claim"] = rows[1]["claim"]
        self.assertFalse(c.validate(rows))

    def test_boundaries(self):
        rows = self.rows
        self.assertIsNotNone(c.match(self.store, [rows], self.data))
        self.assertIsNone(c.match(self.store, [rows, copy.deepcopy(rows)], self.data))
        extra = c.pieces("Assume a delay. " + self.text)
        self.assertIsNone(c.match(self.store, [rows], extra))
        self.assertFalse(c.handle(self.text, self.store, {}, None, None))
        self.store.entries[contract_id(c.key(0))] = dict(
            program=[c.VERSION, c.encode([rows])]
        )
        run = {}
        self.assertTrue(
            c.handle(
                self.text,
                self.store,
                run,
                lambda *args: None,
                lambda *args, **kwargs: None,
            )
        )
        self.assertEqual(run["answer"], "40 chips")

    def test_all_supporting_records_must_still_exist(self):
        missing = [
            self.rows[1]["source"],
            contract_id(c.graph(bytes.fromhex(c.POSTFIX[1]))),
        ]
        for key in missing:
            record = self.store.entries.pop(key)
            self.assertIsNone(c.match(self.store, [self.rows], self.data))
            self.store.entries[key] = record

    def test_mismatched_unit_rejected(self):
        rows = self.rows
        rows[0]["unit"] = "bill"
        self.assertFalse(c.validate(rows))


if __name__ == "__main__":
    unittest.main()
