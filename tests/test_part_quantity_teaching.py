from fractions import Fraction
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_graph_codec import pack_graph
from moc_part_quantity import bind, PART_QUANTITY_CONTRACT
from moc_part_quantity_teaching import evaluate, expression_graph, qualify, _visible_claim
from moc_ram import RamAdmissions, numeric_receipt_qualified


SOURCE = ("Each slice of cheesecake contains 350 calories.  If there are a total of "
          "2800 calories in every cheesecake, and Kiley ate 25% of the cheesecake, "
          "how many slices of cheesecake did Kiley eat?")
ANSWER = "Kiley ate 2 slices of cheesecake.\n\n2800 ÷ 350 = 8 slices; 25% of 8 = 2 slices."


def receipt(request_id, answer):
    return {"route": "inkling", "finish_reason": "eos", "id": request_id, "prompt_rows": 22,
            "decode_rows": 8, "teacher_adapter": "native", "answer": answer}


class QuantityTeachingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = RamAdmissions(self.path)
        self.frame = bind(SOURCE)
        self.primary = receipt("primary", ANSWER)

    def teacher(self, expression="(whole/per_unit)*share", *, wrong_check=False, provider="native"):
        def respond(messages, **options):
            challenge = bind(messages[1]["content"])
            if challenge:
                result = Fraction(challenge.whole * challenge.share, challenge.per_unit)
                answer = int(result) + int(wrong_check)
                output = {"arithmetic":f"{challenge.whole} / {challenge.per_unit} * {challenge.share} = {answer}",
                          "selected_units":answer, "unit":challenge.unit}
                key = "case-" + str(result)
            else:
                output, key = {"expression": expression}, "proposal"
            return dict(receipt(key, str(output)), structured=output, teacher_adapter=provider)
        return respond

    def test_actual_graph_reopens_with_original_ordered_edges(self):
        observations = []
        r = qualify(self.store, SOURCE, self.frame, self.primary, teacher=self.teacher(),
                    observe=observations.append)
        self.assertTrue(numeric_receipt_qualified(r["evidence"]))
        self.assertEqual([x["id"] for x in observations], ["proposal", "case-16", "case-21", "case-24"])
        reloaded = RamAdmissions(self.path).lookup_execution(PART_QUANTITY_CONTRACT)
        graph = reloaded["graph"]
        payload = pack_graph(graph, reloaded["program"])
        self.assertEqual(tuple(map(len, payload)), (7, 4))
        changed = bind(self.frame.changed_prompt(63, 7, Fraction(1, 3)))
        value, visits = evaluate(graph, changed)
        self.assertEqual(value, 3)
        self.assertEqual([s["operation"] for s in visits], ["whole", "per_unit", "divide", "share", "multiply"])
        self.assertEqual(visits[-1]["operand_nodes"], [2, 3])

    def test_packed_index_sleep_image_and_memory_inspector_preserve_all_operands(self):
        from moc_memory import Projection, Record, op_types
        from moc_packed_index import PackedIndex
        from moc_sleep import discover, load_roots, pack
        from moc_sleep_direct import DirectImage

        r = qualify(self.store, SOURCE, self.frame, self.primary, teacher=self.teacher())
        roots = load_roots(self.path)
        self.assertEqual(len(roots), 1)
        self.assertEqual(discover(roots), {})
        image = DirectImage(pack(roots, {})[0])
        self.addCleanup(image.close)
        for lookup in (PackedIndex(self.store), image):
            row = lookup.lookup_execution(PART_QUANTITY_CONTRACT)
            self.assertTrue(row["numeric_qualified"])
            self.assertEqual(list(row["graph"]["nodes"]), r["graph"]["nodes"])
            self.assertEqual(evaluate(row["graph"], self.frame)[0], 2)

        graph = r["graph"]
        record = Record(PART_QUANTITY_CONTRACT, [n["op"] for n in graph["nodes"]], r["evidence"], graph=graph)
        model = Projection([record])
        self.assertEqual(sum(label.startswith("Operand ") for _, _, label in model.edges), 4)
        for op in ("whole", "per_unit", "share"):
            self.assertEqual(op_types(record, op)[0], "Request binding")

    def test_one_numeric_repair_preserves_failure_and_requires_a_third_unguided_case(self):
        base = self.teacher()
        def adapter(*, fail_last):
            def teacher(messages, **options):
                q = bind(messages[-1]["content"])
                if q and "total_units" in options["response_schema"]["properties"]:
                    return dict(receipt("split", "two counts"), structured={"total_units":28,"selected_units":21})
                if q and (q.whole == 2100 or (fail_last and q.whole == 1728)):
                    return dict(receipt("failed-"+str(q.whole), "wrong count"), structured={"arithmetic":"whole = 28", "selected_units":28, "unit":"slice"})
                return base(messages, **options)
            return teacher
        with self.assertRaises(ValueError):
            qualify(self.store, SOURCE, self.frame, self.primary, teacher=adapter(fail_last=True))
        self.assertIsNone(self.store.lookup_execution(PART_QUANTITY_CONTRACT))
        lesson = qualify(self.store, SOURCE, self.frame, self.primary, teacher=adapter(fail_last=False))
        cases = lesson["evidence"]["changed_inputs"]
        self.assertEqual(len(cases),3)
        self.assertEqual(cases[1]["first_answer"]["selected_units"],28)
        self.assertFalse(cases[1]["first_answer_verified"])
        self.assertEqual(cases[1]["repair_answer"],{"total_units":28,"selected_units":21})
        self.assertTrue(cases[2]["first_answer_verified"])
        self.assertEqual(cases[2]["output"],"24")

    def test_grounded_arithmetic_work_checks_implicit_results_and_all_source_role_dependencies(self):
        from moc_part_quantity_teaching import _verified_work
        frame = bind(self.frame.changed_prompt(2100,75,Fraction(3,4)))
        for valid in ("2100 ÷ 75 × 3/4", "2,100 ÷ 75 = 28 slices; 28 × 3/4 = 21 slices",
                      "(2100 * 0.75) / 75 = 21"):
            self.assertTrue(_verified_work(valid,frame,21),valid)
        for bad in ("21", "3*7", "2100/75", "2100/75*3/4=28", "2100/75*3/4=21 apples",
                    "2100/75*3/4*75/75", "2100/75*3/4; 3*7", "28*3/4", "1+20", "6**2"):
            self.assertFalse(_verified_work(bad,frame,21),bad)

    def test_consistently_wrong_worked_final_or_count_unit_forbids_learning(self):
        for unit, value in (("slice", 999), ("grams", 16)):
            def teacher(messages, **opts):
                q = bind(messages[-1]["content"])
                if q:
                    if "total_units" in opts["response_schema"]["properties"]:
                        obj = {"total_units":int(q.whole/q.per_unit), "selected_units":999}
                        return dict(receipt("repair", "wrong final"), structured=obj)
                    obj = {"arithmetic":f"Final = {value}", "selected_units":value, "unit":unit}
                    return dict(receipt("try", "worked result"), structured=obj)
                return self.teacher()(messages, **opts)
            with self.assertRaises(ValueError):
                qualify(self.store, SOURCE, self.frame, self.primary, teacher=teacher)
            self.assertIsNone(self.store.lookup_execution(PART_QUANTITY_CONTRACT))

    def test_equivalence_and_domain_boundaries(self):
        for expression in ("whole*share/per_unit", "share*(whole/per_unit)", "whole*(share/per_unit)"):
            graph = expression_graph(expression)
            self.assertEqual(evaluate(graph, self.frame)[0], Fraction(2))
        for expression in ("whole/(per_unit/share)", "whole/per_unit", "2", "whole*per_unit/share",
                           "(whole-per_unit)*share", "whole*share/per_unit*1", "abs(whole*share/per_unit)"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                expression_graph(expression)

    def test_rejection_has_no_effect_on_store(self):
        for teacher in (self.teacher("2"), self.teacher(wrong_check=True), self.teacher(provider="http")):
            with self.assertRaises(ValueError):
                qualify(self.store, SOURCE, self.frame, self.primary, teacher=teacher)
            self.assertIsNone(self.store.lookup_execution(PART_QUANTITY_CONTRACT))
        for bad in (receipt("primary", "Kiley ate 4 slices."), dict(self.primary, finish_reason="limit"),
                    dict(self.primary, decode_rows=None)):
            with self.assertRaises(ValueError):
                qualify(self.store, SOURCE, self.frame, bad, teacher=self.teacher())

    def test_explicit_whole_intermediates_and_digit_grouping(self):
        for answer in ("30 pieces total; one third is 10 pieces. You used 10 pieces.",
                       "You used 10 pieces. (3,000 ÷ 100 = 30 pieces; one third of 30 = 10)"):
            _visible_claim(answer, "piece", Fraction(10), full_count=Fraction(30))
        for answer in ("You used 30 pieces total; you used 10 pieces.",
                       "31 pieces total; you used 10 pieces.", "You used 1,010 pieces.",
                       "You used 10 pieces. Final answer: 30 pieces total."):
            with self.assertRaises(ValueError):
                _visible_claim(answer, "piece", Fraction(10), full_count=Fraction(30))

    def test_conflicting_visible_claim_cannot_count_as_correct(self):
        for answer in ("Kiley ate 2 slices. She ate 3 slices.", "8 slices.", "She ate 2 cakes.",
                       "Kiley did not eat 2 slices.", "She ate 2 slices or 3 slices.",
                       "She ate 2 slices. Final answer: 3.", "Kiley ate 20 calories. 25% of 8 = 2 slices.",
                       "25% of 8 = 2 slices. The answer is 9 grams.", "I didn't eat 2 slices.",
                       "She ate 2 slices. The actual answer, though, was 99 slices.", "She ate 1/0 slices."):
            with self.assertRaises(ValueError):
                _visible_claim(answer, "slice", Fraction(2))
