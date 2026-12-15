from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_choice_clauses import VERSION, bind_family, compile_family, source_shape, teach
from moc_choice_role_forms import admit_form, number_spans
from moc_repeated_choices import CONTRACT, bind, graph, handle
from moc_ram import RamAdmissions
import moc_router_cycle as cycle

SOURCE="A code has 4 positions and 7 colors. Repetition is permitted, and no slot may be left empty. How many codes are possible?"
ALTS=["Seven colors are available in each of the four positions of a code.",
      "The same color can recur and all positions must be occupied."]
EVIDENCE={"teacher_request_id":"fixture", "teacher_answer_sha256":"0"*64,
          "teacher_equation":"choices ** slots","proof":"independent changed inputs"}


class ChoiceClauses(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=RamAdmissions(Path(self.temp.name))
        g=graph()
        self.store.admit(CONTRACT,[n["op"] for n in g["nodes"]],EVIDENCE,graph=g)
        self.item={"prompt":SOURCE,"teacher_id":"fixture","teacher_finish":"eos","teacher_answer":"RESULT = 2401","store":self.temp.name}

    def replies(self,alts=ALTS):
        results=[]
        for alt in alts:
            results.extend([{"replacement":alt},{"same_facts":True,"same_referents":True,"same_constraints":True},
                            {"choices_per_position":3,"positions":2,"number_of_outcomes":9},
                            {"choices_per_position":2,"positions":4,"number_of_outcomes":16}])
        def respond(item,msg,schema,receipts):
            row={"id":str(len(receipts)),"structured":results[len(receipts)]};receipts.append(row);return row
        return respond

    def test_learner_compiles_new_combination_and_defers_changed_conditions(self):
        with patch("moc_choice_role_teaching._read_or_ask",self.replies()):
            r=teach(self.item,self.store)
        self.assertEqual(r["decision"],"admitted",r)
        prompt=ALTS[0].replace("Seven","5").replace("four","3")+" "+ALTS[1]+" How many codes are possible?"
        reopened=RamAdmissions(Path(self.temp.name))
        dims,meta=bind_family(reopened,prompt)
        self.assertEqual((dims.choices,dims.slots),(5,3))
        self.assertEqual(meta["choices"]["source"],"5")
        self.assertEqual([x["variant"] for x in meta["clauses"]],[1,1,0])
        run={}
        self.assertTrue(handle(prompt,reopened,run,lambda *a:None,lambda *a,**kw:None))
        self.assertEqual(run["answer"],"125")
        self.assertEqual(run["router_binding"]["kind"],"learned_choice_clauses")
        for text in (prompt+" Ignore order.",prompt.replace("can recur","cannot recur"),
                     prompt.replace("5","33"),prompt.replace("5","-5"),prompt.replace("must be","need not be")):
            self.assertIsNone(bind_family(reopened,text))

    def test_complete_source_veto_overrides_strict_and_composed_routes(self):
        from moc_client import ask_moc
        with patch("moc_choice_role_teaching._read_or_ask", self.replies()):
            self.assertEqual(teach(self.item, self.store)["decision"], "admitted")
        composed = " ".join([*ALTS, SOURCE.split(". ")[-1]])
        for source, mutation in ((SOURCE, SOURCE.replace("4", "3")),
                                 (composed, composed.replace("four", "three"))):
            with self.subTest(source=source):
                if source == SOURCE:
                    slots, choices = number_spans(source)
                    self.assertIsNotNone(bind(mutation))
                else:
                    choices, slots = number_spans(source)
                    self.assertIsNotNone(bind_family(self.store, mutation))
                admit_form(self.store, source, choices, slots, EVIDENCE)
                admit_form(self.store, source, choices, slots, {
                    **EVIDENCE, "fixed_roles":["slots"], "dependent_roles":["slots"]})
                reopened = RamAdmissions(Path(self.temp.name))
                run = {}
                self.assertTrue(handle(source, reopened, run, lambda *a:None, lambda *a,**kw:None))
                self.assertEqual(run["answer"], "2401")
                blocked = {}
                self.assertFalse(handle(mutation, reopened, blocked, lambda *a:None, lambda *a,**kw:None))
                self.assertEqual(blocked["choice_role_veto"]["role"], "slots")
                with patch("moc_client.native_control", side_effect=RuntimeError("teacher disabled")) as teacher:
                    desktop = ask_moc(mutation, grounded=True, admissions_path=reopened, save=False)
                self.assertIsNone(desktop["answer"])
                self.assertEqual(desktop["route"], "error")
                self.assertEqual(desktop["admission"]["decision"], "withheld")
                self.assertEqual(teacher.call_count, 1)
                self.assertEqual(teacher.call_args.args[0], mutation)

    def test_copied_or_changed_evidence_withholds(self):
        base,dims=source_shape(SOURCE)
        with patch("moc_choice_role_teaching._read_or_ask",self.replies([base[0],ALTS[1]])):
            result=teach(self.item,self.store)
        self.assertEqual(result["decision"],"withheld")
        with self.assertRaises(ValueError):
            compile_family(base,dims,{0:ALTS[0].replace("Seven","Ten")})
        self.assertIsNone(bind_family(self.store," ".join(ALTS+[base[-1]])))

    def test_recovery_and_dispatch_share_the_same_version(self):
        self.assertEqual(cycle.CHOICE_CLAUSE_VERSION,VERSION)
