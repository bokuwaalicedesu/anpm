from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from moc_admission import ram_admission_store
import moc_food_science as food


class FoodPathTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store=ram_admission_store(Path(folder.name)/"store")
        self.addCleanup(patch.stopall)
        patch("moc_food_science._check_ram").start()
        patch.dict("os.environ",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off").start()

    def teach_fixtures(self, root, learn=True):
        calls=[]
        def site_teacher(query, *_args, answer_choices=None, **kwargs):
            if not learn:
                self.fail("An already learned domain called the teacher.")
            calls.append(query)
            if not answer_choices:
                answer="\n".join(c["note"] for c in food._curriculum()["cards"] if c["root"]==root)
            elif "SUPPORTED" in answer_choices:
                answer="INSUFFICIENT" if "minutes" in query else "SUPPORTED"
            else:
                card=next(c for c in food._curriculum()["cards"] if f'"{c["relation"]}"?' in query
                          and f'For {", ".join(c["inputs"])},' in query)
                answer=card["expected"]
            return dict(id=str(len(calls)),route="inkling",answer=answer,prompt_rows=10,decode_rows=2,
                        finish_reason="eos",teacher_provider="fixture",teacher_adapter="mock")
        stages=[]
        def record(*a,**k): stages.append((a,k))
        run={}
        self.assertTrue(food.handle(f"Teach ANPM basic {root} for food science.",self.store,None,run,
                                    record,record,site_teacher,320))
        return run,stages

    def test_three_roots_required_and_restart_safe(self):
        query=food._bind("Describe the digestion and absorption of starch from potatoes.")
        for i,root in enumerate(food.ROOTS):
            self.assertEqual(food.paths_for(self.store,query),[])
            self.teach_fixtures(root)
        self.teach_fixtures("chemistry",learn=False)
        new=ram_admission_store(Path(self.store.path))
        with patch.object(food, "_curriculum", side_effect=AssertionError("Serving read the grader")):
            paths=food.paths_for(new,query)
        self.assertEqual(len(paths),1)
        self.assertEqual([e["root"] for e in paths[0]],list(food.ROOTS))
        self.assertIn("Potatoes provide",food._render(paths))
        path=food._pack_path(new,1)
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            food.paths_for(new,query)

    def test_revoked_proof_blocks_a_previously_resident_edge(self):
        for root in food.ROOTS:
            self.teach_fixtures(root)
        query=food._bind("Describe the chemical link between the calcium in milk and bones.")
        path,=food.paths_for(self.store,query)
        edge=path[1]
        relation=food._relation(food.NAMES.index(edge["start"]),food.RELATIONS.index(edge["relation"]),
                                food.NAMES.index(edge["end"]))
        food.record_trial(self.store,domain=food.DOMAIN,relation=relation,source_id=edge["source_id"],
                          teacher_id="contradiction",checks={"target":False,"control":True})
        self.assertEqual(food.paths_for(self.store,query),[])

    def test_wrong_roles_compounds_unknown_and_conditional_foods_defer(self):
        for prompt in ("Do bones supply calcium in milk?", "How does raw potato cure illness?",
                       "How does calcium in milk support bones if I have kidney disease?",
                       "Which supplement cures bone pain?", "Trace rice and cheese to bones.",
                       "Where is starch absorbed after eating 150 g rice?",
                       "What if calcium in milk does not support bones?"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(food._bind(prompt))

    def test_teach_wording_and_transfer_to_other_foods(self):
        from moc_food_wording import status
        for root in food.ROOTS:
            self.teach_fixtures(root)
        sequence=[]
        def answer(prompt,*args,answer_choices=None,**kwargs):
            sequence.append(prompt)
            if not answer_choices:
                out="Dietary calcium is part of the mineral in bones."
            elif "How many grams" in prompt:
                out="QUANTITY"
            elif "Do bones produce" in prompt:
                out="REVERSED"
            else:
                out="BONE"
            return dict(id=str(len(sequence)),route="inkling",answer=out,prompt_rows=9,decode_rows=1,
                        finish_reason="eos",teacher_adapter="test",teacher_provider="test")
        def record(*args,**kwargs): pass
        run={}
        food.handle("Explain how the calcium in yogurt helps build and maintain bones.",
                    self.store,None,run,record,record,answer,400)
        self.assertEqual(run["route"],"inkling")
        self.assertEqual(status(self.store,"BONE")["scope"],"promoted")
        self.assertEqual(len(sequence),5)
        fresh={}
        food.handle("Describe how calcium from milk supports healthy bones.",
                    self.store,None,fresh,record,record,lambda *a,**k:self.fail("unexpected native call"),400)
        self.assertEqual(fresh["route"],"moc")
        self.assertEqual(fresh["food_wording"]["scope"],"promoted")

    def test_semantic_roles_reject_qualifiers_and_reversed_relations(self):
        from moc_food_wording import bind
        for prompt in ("How do bones build cheese from calcium?",
                       "How does glucose absorb starch from rice?",
                       "Does milk prevent bone disease?",
                       "How does calcium from milk support bones and cure an illness?",
                       "Should I use cheese to replace my treatment?",
                       "What is the amount of calcium from yogurt that reaches my bones?",
                       "Does the starch in pasta absorb sugar?",
                       "Explain how the calcium in milk improves bones or the brain."):
            with self.subTest(prompt=prompt):
                self.assertIsNone(bind(prompt,food.FOODS))
    
    def test_wrong_target_from_teacher_cannot_create_an_edge(self):
        def wrong(question,*args,answer_choices=None,**kwargs):
            answer=("Rice, pasta, bread and potatoes supply starch. Cheese, milk and yogurt provide calcium."
                    if not answer_choices else "INSUFFICIENT" if "minutes" in question else
                    "SUPPORTED" if "SUPPORTED" in answer_choices else "UNSPECIFIED")
            return dict(id=question,route="inkling",answer=answer,prompt_rows=5,decode_rows=2,finish_reason="eos")
        run={}
        food.handle("Teach ANPM basic nutrition for food science.",self.store,None,run,lambda *a:None,
                    lambda *a,**k:None,wrong,500)
        self.assertFalse(food._edges(self.store,0))
