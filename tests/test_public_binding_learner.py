import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_public_binding import Router, challenges, check_equation, proposal, qualify


SOURCE = "A tablet costs $160 before a 25% discount. How much would I pay?"
RECORD = dict(base_span="160", rate_span="25", unit_span="$", request_span="How much would I pay",
              operation="remaining", result="120", equation="160 - 160 * 25 / 100 = 120")


def native(text, answer, req="example"):
    return dict(id=req, prompt=text, answer=answer, route="inkling", finish_reason="eos", prompt_rows=32)


def source(**overrides):
    return proposal(SOURCE, "120", native(SOURCE, json.dumps({**RECORD, **overrides})))


def lesson():
    candidate = source()
    tasks = challenges(SOURCE, candidate)
    answers = [native(tasks[0]["prompt"], "272 dollars\n320 * (1 - 15 / 100) = 272", "values"),
               native(tasks[1]["prompt"], "40 dollars\n160 * 25 / 100 = 40", "contrast")]
    return tasks, answers, candidate


class TestLearnedBindings(unittest.TestCase):
    def test_original_spans_and_independent_scalar(self):
        self.assertEqual(source()["bindings"], dict(base="160",rate="25",unit="dollars",operation="remaining"))
        for bad in (dict(base_span="16"), dict(rate_span="160"), dict(unit_span="dollars"),
                    dict(request_span="What was left"), dict(result="40"),dict(operation="amount_lost"),
                    dict(equation="120 = 120")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                source(**bad)
        with self.assertRaises(ValueError):
            proposal(SOURCE, "121", native(SOURCE,json.dumps(RECORD)))

    def test_counterfactuals_cannot_reuse_original_or_drop_contrast(self):
        tasks, answers, candidate = lesson()
        self.assertEqual(tasks[0]["prompt"], SOURCE.replace("160","320").replace("25","15"))
        self.assertEqual(tasks[1]["bindings"]["operation"], "amount_lost")
        for invalid in (answers[:1], [answers[0],answers[0]], [answers[0],native(SOURCE,answers[1]["answer"],"other")],
                        [answers[0],native(tasks[1]["prompt"],"120 dollars\n160 * 0.75 = 120","wrong")]):
            with self.assertRaises(ValueError):
                qualify(SOURCE,candidate,tasks,invalid)
        qualified=qualify(SOURCE,candidate,tasks,answers)
        self.assertEqual(len(qualified["checks"]),2)

    def test_fresh_request_and_guarded_scope(self):
        tasks, answers, candidate = lesson()
        router=Router()
        fresh="A printer priced at 96 euros carries a 10% coupon. What price would I pay?"
        self.assertIsNone(router.bind(fresh))
        router.learn(qualify(SOURCE,candidate,tasks,answers))
        self.assertEqual(router.bind(fresh),dict(operation="remaining",base="96",rate="10",unit="euros"))
        for other in ("A sale price was $80 after a 10% discount. What would I pay normally?",
                      "A $200 kettle has a 10% coupon. How much less will I pay?",
                      "A $200 kettle has a 10% coupon. What did I pay in euros?",
                      "A $200 kettle has a 10% coupon. What did I pay and save?",
                      "A $200 kettle has a 10% coupon. What were my savings?",
                      "A $200 kettle has a 10% coupon. What will I pay for two kettles?",
                      "A kettle has a 10% coupon. What will I pay?",
                      "A $200 kettle has a 10% coupon and $4 shipping. What will I pay?"):
            with self.subTest(other=other):
                self.assertIsNone(router.bind(other))

    def test_unit_annotations_prove_one_matching_base(self):
        b=dict(base="100",rate="20",unit="dollars",operation="amount_lost")
        text="20 dollars\n100 dollars * 0.20 = 20 dollars"
        graph, audit=check_equation(native(SOURCE,text), b)
        self.assertEqual(audit["raw_equation"], text.splitlines()[1])
        self.assertEqual(audit["equation_parser"], "unit_marked_base")
        self.assertTrue(graph["nodes"])
        for expr in ("100 euros * 0.20", "100 * 20 dollars / 100", "100 * 20 / 100 dollars",
                     "100 dollars * 20 / 100 dollars"):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                check_equation(native(SOURCE, "20 dollars\n" + expr + " = 20"), b)

    def test_teacher_labels_novel_words_and_keeps_context(self):
        original="Ada had $160 and she stashed away 25%. How much did she retain?"
        rec={**RECORD, "request_span":"How much did she retain"}
        candidate=proposal(original, "120", native(original, json.dumps(rec)))
        tasks=challenges(original, candidate)
        _, answers, _ = lesson()
        observed=[{**answer, "prompt":t["prompt"]} for t,answer in zip(tasks,answers)]
        trained=qualify(original,candidate,tasks,observed)
        self.assertIsNone(trained["features"])
        self.assertEqual(trained["lexical"]["head"], "retain")
        router=Router()
        router.learn(trained)
        new="Leslie owned $360 and stashed away 15%. How much did he retain?"
        self.assertEqual(router.bind(new)["base"], "360")
        self.assertIsNone(router.bind(new.replace("stashed away","added")))
        self.assertIsNone(router.bind(new.replace("15%", "about 15%")))
        self.assertIsNone(router.bind(new.replace("retain", "claim")))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"learned.bin"
            router.dump(p)
            self.assertEqual(Router.load(p).bind(new),router.bind(new))
            self.assertTrue(all(trained["evidence"]["source_prompt_sha256"] == next(iter(origins)).hex()
                                for origins in Router.load(p).rules.values()))

    def test_idempotent_merge_and_damage_detection(self):
        tasks, answers, candidate=lesson()
        trained=qualify(SOURCE,candidate,tasks,answers)
        a,b=Router(),Router()
        a.learn(trained)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"router.bin"
            a.dump(path)
            original=path.read_bytes()
            b.dump(path)
            b.learn(trained)
            b.dump(path)
            self.assertEqual(original,path.read_bytes())
            self.assertEqual(b.rules,Router.load(path).rules)
            self.assertLess(len(original),180)
            path.write_bytes(original[:-1])
            with self.assertRaises(ValueError):
                Router.load(path)
