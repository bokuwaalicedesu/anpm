from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_admission import RamAdmissions
import moc_choice_role_teaching as teacher
from moc_repeated_choices import CONTRACT,graph

QUESTION="A pattern has 3 places. Each independently takes one of 4 figures. Every place is used. How many patterns exist?"
SOURCE=dict(prompt=QUESTION,teacher_answer="64 different patterns.",teacher_id="source",id="lesson",curriculum=True)
FACTS=dict(position_phrase="3 places",positions=3,alternatives_phrase="4 figures",alternatives=4,
           ordered=True,all_filled=True,independent_with_reuse=True,asks_count=True)


class ChoiceRoleTeaching(unittest.TestCase):
    def test_incomplete_structured_native_probe_retries_with_receipt(self):
        from moc_connected_teacher import IncompleteStructuredResponse
        packet=dict(messages=[],budget=440,schema={"type":"object"})
        failure=IncompleteStructuredResponse(dict(id="first",finish_reason="limit",decode_rows=440))
        with patch("moc_connected_teacher.request_teacher",side_effect=[failure,dict(id="ok",structured={})]) as native:
            result=teacher.complete_worker_probe(packet)
        self.assertEqual(result["incomplete_attempts"],[dict(id="first",finish_reason="limit",decode_rows=440,budget=440)])
        self.assertEqual([c.kwargs["max_tokens"] for c in native.call_args_list],[440,880])
        with patch("moc_connected_teacher.request_teacher",side_effect=ValueError("incorrect model identity")) as native:
            with self.assertRaisesRegex(ValueError,"incorrect model identity"):
                teacher.complete_worker_probe(packet)
        native.assert_called_once()

    def test_both_incomplete_budgets_preserve_receipts_and_withhold(self):
        from moc_connected_teacher import IncompleteStructuredResponse
        attempts=[IncompleteStructuredResponse(dict(id=str(i),finish_reason="length",decode_rows=n))
                  for i,n in enumerate((440,880))]
        with patch("moc_connected_teacher.request_teacher",side_effect=attempts):
            result=teacher.complete_worker_probe(dict(messages=[],budget=440,schema={"type":"object"}))
        self.assertTrue(result["qualification_incomplete"])
        self.assertEqual([r["budget"] for r in result["incomplete_attempts"]],[440,880])

    def test_eligibility_is_limited_to_computable_original(self):
        self.assertTrue(teacher.compatible(SOURCE))
        for diff in ({"teacher_answer":"63 patterns."},{"teacher_answer":"7 or 64 patterns."},{"image_present":True}):
            self.assertFalse(teacher.compatible({**SOURCE,**diff}))
        with TemporaryDirectory() as tmp,patch.object(teacher,"source_roles") as model:
            self.assertIsNone(teacher.teach(SOURCE,RamAdmissions(Path(tmp)),"basic_math",None))
            model.assert_not_called()

    def test_source_quotation_must_identify_one_occurrence(self):
        prompt="Choose 3, then repeat 3 times."
        nums,_=teacher.options(prompt)
        self.assertIsNone(teacher._ground(prompt,"3",3,nums))
        self.assertEqual(teacher._ground(prompt,"3 times",3,nums)["start"],prompt.rindex("3"))
        self.assertIsNone(teacher._ground(prompt,"3 positions",3,nums))

    def test_withhold_on_source_or_scope_disagreement(self):
        with TemporaryDirectory() as tmp:
            store=RamAdmissions(Path(tmp))
            g=graph()
            store.admit(CONTRACT,[n["op"] for n in g["nodes"]],{"teacher_request_id":"fixture","proof":"fixture","teacher_answer_sha256":"5"*64,"teacher_equation":"c**s"},graph=g)
            with patch.object(teacher,"source_roles",return_value={**FACTS,"independent_with_reuse":False}):
                self.assertEqual(teacher.teach(SOURCE,store,"basic_math",None)["decision"],"withheld")
            def inconsistent(item,prompt,cache):
                cache.append({"id":"scope"})
                return {"ordered_distinctions":True,"may_reuse_freely":True}
            with patch.object(teacher,"source_roles",return_value=FACTS),patch.object(teacher,"_affected_scope",inconsistent):
                self.assertEqual(teacher.teach(SOURCE,store,"basic_math",None)["decision"],"withheld")
            self.assertEqual(len(store.snapshot(include_evidence=False)[0]),1)

    def test_original_short_claim_and_negative(self):
        self.assertEqual(teacher.visible_count("64 distinct patterns."),64)
        self.assertIsNone(teacher.visible_count("64 patterns if repetitions are allowed."))
        self.assertIsNone(teacher.visible_count("ANSWER = 35\nThe total is 36."))


    def test_masked_count_dependency_is_bound_to_source_and_value(self):
        prompt="Use two chambers. Both chambers must be filled. There are four colors."
        s,c=teacher.options(prompt)[0]
        def masked(item,messages,schema,cache):
            scope=messages[-1]["content"]
            node={"id":str(len(cache)),"structured":{"literal":"Both chambers","implied_number":2}}
            cache.append(node)
            return node
        with patch.object(teacher,"_read_or_ask",masked):
            deps=teacher.dependencies({},prompt,c,s,[])
        self.assertEqual(set(deps),{"slots"})
        self.assertEqual(deps["slots"]["quote"],"Both chambers")

    def test_source_rules_reject_missing_confirmations(self):
        s,c=teacher.options(QUESTION)[0][0],teacher.options(QUESTION)[0][-1]
        self.assertEqual(teacher.variable_role_proof(SOURCE,"choices",c,s,[],[],[],[])[0],{})
        self.assertIsNone(teacher.visible_count(None))
