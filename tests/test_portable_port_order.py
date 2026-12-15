from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_goods_ir import PORTS, order_for_ports
from moc_portable_answers import offline_answer
from moc_portable_teaching import submit_lesson
from moc_ram import RamAdmissions

PROMPT="How much tax and total for 3 soup bowls at $5.00 each with 10% sales tax?"
FUNCTIONS={
    "line_subtotal":"def extend(price, quantity):\n return price*quantity",
    "exclusive_tax":"def levy(subtotal, rate):\n tax=(subtotal*rate+5000)//10000\n return tax,subtotal+tax"
}


class PortOrderTests(unittest.TestCase):
    def teach(self,store,name):
        result=submit_lesson(store,name,name,{"implementation":FUNCTIONS[name]},
                             {"id":name,"teacher_identity":{"adapter":"fixture","model":name},"finish_reason":"eos"})
        self.assertEqual(result["status"],"admitted")

    def test_reversed_declarations_teachers_and_admission_order_keep_the_same_typed_edge(self):
        with TemporaryDirectory() as folder:
            store=RamAdmissions(Path(folder))
            for name in ("exclusive_tax","line_subtotal"):
                self.teach(store,name)
            expected=offline_answer(store,PROMPT)
            self.assertEqual(expected["status"],"answered")
            with patch.dict(PORTS,dict(reversed(list(PORTS.items()))),clear=True):
                actual=offline_answer(store,PROMPT)
            self.assertEqual(actual,expected)
            self.assertEqual([p["capability"] for p in actual["pathways"]],["line_subtotal","exclusive_tax"])
            self.assertEqual(actual["connections"],[{"from":actual["pathways"][0]["graph_id"],
                        "to":actual["pathways"][1]["graph_id"],"port":"subtotal_cents","value":1500}])
            self.assertEqual(actual["outputs"],{"subtotal_cents":1500,"tax_cents":150,"total_cents":1650})

    def test_missing_either_or_ambiguous_producer_never_executes_a_partial_plan(self):
        for present in FUNCTIONS:
            with self.subTest(present=present),TemporaryDirectory() as folder:
                db=RamAdmissions(Path(folder))
                self.teach(db,present)
                with patch("moc_portable_answers.expressions",side_effect=AssertionError("unexpected execution")):
                    answer=offline_answer(db,PROMPT)
                    self.assertEqual(answer["status"],"deferred")
                    self.assertEqual(answer["pathways"],[])
                    self.assertIn(next(k for k in FUNCTIONS if k!=present),answer["reason"])
                    with patch.dict(PORTS,{"another":(("price","quantity"),("subtotal",))}):
                        answer=offline_answer(db,PROMPT)
                        self.assertEqual(answer["status"],"deferred")
                        self.assertIn("unique",answer["reason"])

    def test_a_deeper_acyclic_chain_is_ordered_from_the_requested_outputs(self):
        contract={"C":(("sum","scale"),("total",)), "unused":(("other",),("irrelevant",)),
                  "B":(("extended","bonus"),("sum",)),"A":(("price","qty"),("extended",))}
        self.assertEqual(order_for_ports(("total","sum"),{"price","qty","bonus","scale"},contract),["A","B","C"])
        contract["A"]=(("total",),("extended",))
        with self.assertRaisesRegex(ValueError,"Cyclic"):
            order_for_ports(("total",),{"price","qty","bonus","scale"},contract)
