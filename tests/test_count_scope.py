from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_choice_role_forms import number_spans
from moc_count_scope import ScopeModel,_model,bind_scope,publish
from moc_count_scope_teacher import formula_matches
from moc_ram import RamAdmissions
from moc_repeated_choices import CONTRACT,graph,handle


def fixture(prompt,choice_noun,slot_noun,objective,c,s,qual=True,group="fixture"):
    # An independently tagged receipt fixture, not runtime vocabulary.
    cs,ss=number_spans(prompt)[:2]
    return dict(prompt=prompt,qualified=qual,source_group=group,label_id=group,solve_id=group+"-verified",
        names={"choices_noun":choice_noun,"slots_noun":slot_noun,"outcomes_noun":objective},
        spans={"choices":cs,"slots":ss},fixed={"choices":False,"slots":False},
        annotation=dict(choices=c,slots=s,choices_span=cs["text"],slots_span=ss["text"],ordered=True,
            filled=True,independent_reuse=qual,total_count=True,ordered_evidence="Order matters",
            filled_evidence="Occupy all places",independent_reuse_evidence="Reuse is free" if qual else "Reuse is forbidden",
            total_count_evidence="How many records"))


A="Choose 4 sounds for 3 beats. Order matters. Occupy all places. Reuse is free. How many records?"
B="Choose 7 paints for 2 rows. Order matters. Occupy all places. Reuse is free. How many records?"
C="Choose 5 textures for 4 cells. Order matters. Occupy all places. Reuse is free. How many records?"


class CountScope(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=RamAdmissions(Path(self.temp.name));g=graph()
        self.store.admit(CONTRACT,[n["op"] for n in g["nodes"]],dict(teacher_request_id="source",proof="enumerated",
            teacher_equation="c**s",teacher_answer_sha256="0"*64),graph=g)
        self.rows=[fixture(p,c,s,"records",n,m,group=str(i)) for i,(p,c,s,n,m) in enumerate(
            ((A,"sounds","beats",4,3),(B,"paints","rows",7,2),(C,"textures","cells",5,4)))]
        for source in self.rows[:]:
            d=dict(source,prompt=source["prompt"].replace("Reuse is free","Reuse is forbidden"),qualified=False,
                   label_id="deny"+source["label_id"],annotation={**source["annotation"],"independent_reuse":False,
                   "independent_reuse_evidence":"Reuse is forbidden"})
            self.rows.append(d)

    def test_complete_frame_reuses_graph_and_typed_units_compose(self):
        r=publish(self.store,self.rows)
        self.assertEqual(r["decision"],"admitted",r)
        loaded=RamAdmissions(self.store.path)
        fresh=A.replace("4 sounds","6 paints").replace("3 beats","2 cells")
        fresh=fresh.replace("Order matters. Occupy all places.","Occupy all places. Order matters.")
        got=bind_scope(loaded,fresh)
        self.assertEqual((got[0].choices,got[0].slots),(6,2))
        run={}
        self.assertTrue(handle(fresh,loaded,run,lambda *a:None,lambda *a,**kw:None))
        self.assertEqual(run["answer"],"36")
        self.assertIsNone(bind_scope(loaded,A.replace("Reuse is free","Reuse is forbidden")))
        self.assertIsNone(bind_scope(loaded,fresh+" The first two must match."))

    def test_authoritative_learned_cardinality_and_checked_output_type(self):
        self.assertTrue(formula_matches("4**3",4,3))
        self.assertTrue(formula_matches("4*4*4",4,3))
        for expr in ("4**3 + 1", "3**4", "1/4","64","abs(4)**3"):
            self.assertFalse(formula_matches(expr,4,3))
        other=A.replace("3 beats","2 beats").replace("Occupy all places","Occupy both beats")
        r=fixture(other,"sounds","beats","records",4,2,group="second")
        r["annotation"]["filled_evidence"]="Occupy both beats"
        run=ScopeModel({**_model([r]),"cardinals":[{"role":"slots","cue":["both"],"value":2}]})
        self.assertEqual(run.predict(other)[0].slots,2)
        self.assertIsNone(run.predict(other.replace("2 beats","5 beats")))

    def test_qualified_imperative_reaches_the_graph_without_a_question_mark(self):
        prompt=A.replace("How many records?","Report the number of complete records.")
        row=fixture(prompt,"sounds","beats","records",4,3,group="imperative")
        row["annotation"]["total_count_evidence"]="Report the number of complete records"
        publish(self.store,self.rows+[row])
        self.assertEqual(bind_scope(self.store,prompt)[0].choices,4)
        self.assertIsNone(bind_scope(self.store,prompt.replace("Report the number of complete records.", "")))

    def test_unbound_numeral_keeps_its_value_in_every_generation(self):
        source=A.replace("Occupy all places","Occupy exactly one place per beat")
        row=fixture(source,"sounds","beats","records",4,3)
        row["annotation"]["filled_evidence"]="Occupy exactly one place per beat"
        payload=_model([row])
        for legacy in (False,True):
            if legacy:
                payload.pop("literal_pins")
                payload["source_pins"]=[]
            model=ScopeModel(payload)
            self.assertEqual(model.predict(source)[0].choices,4)
            self.assertEqual(model.predict(source.replace("4 sounds","5 sounds"))[0].choices,5)
            self.assertIsNone(model.predict(source.replace("one place","two place")))

    def test_lexical_scores_only_nominate_in_a_reopened_store(self):
        from moc_client import ask_moc
        from moc_count_scope import inspect_scope
        from moc_count_scope_classifier import LexicalScope
        from moc_repeated_choices import Dimensions
        publish(self.store,self.rows)
        reopened=RamAdmissions(self.store.path)
        source="I have four unusual marks. There are three positions. How many arrangements?"
        # Force a perfect-looking semantic vote independent of threshold settings.
        proposed=(Dimensions(4,3),{"kind":"learned_count_scope_classifier","verified_guards":{}})
        with patch.object(LexicalScope,"predict",return_value=proposed):
            self.assertIsNone(bind_scope(reopened,source))
            self.assertEqual(inspect_scope(reopened,source)[1]["authority"],"nomination_only")
            with patch("moc_client.native_control",side_effect=RuntimeError("teacher offline")) as teacher:
                run=ask_moc(source,grounded=True,admissions_path=reopened,save=False)
            self.assertIsNone(run["answer"])
            self.assertEqual(run["count_scope_nomination"]["authority"],"nomination_only")
            teacher.assert_called_once()
            self.assertEqual(teacher.call_args.args[0],source)

    def test_late_graph_admission_and_duplicate_observation_share_one_background_job(self):
        from moc_count_scope_teacher import enqueue_scope,VERSION
        import os
        item={"kind":"request","id":"original","teacher_id":"fixture","teacher_finish":"eos",
              "prompt":A,"teacher_answer":"64","image_present":False}
        packet={"role_form":{"decision":"verified"},"proposed_domain":"basic_math"}
        with patch.dict(os.environ,{"ANPM_ROUTER_TEACHING":"manual"}):
            job=enqueue_scope(self.store,{**item,"id":"later","review_of":"original",
                                  "review_key":"choice-role-source-review-v4/original","curriculum":True},packet)
            self.assertEqual(job["decision"],"queued")
            duplicate=enqueue_scope(self.store,item,packet)
            self.assertEqual(duplicate["id"],job["id"])
            self.assertEqual(duplicate["decision"],"duplicate")
            self.assertIsNone(enqueue_scope(self.store,{**item,"review_key":VERSION+"/original","curriculum":True},packet))

    def test_wrong_boundary_refuses_publication_and_partial_data_cannot_replace(self):
        adverse={**self.rows[0],"qualified":False,"label_id":"adversary"}
        out=publish(self.store,self.rows,validation=[adverse])
        self.assertEqual(out["decision"],"withheld")
        self.assertIsNone(bind_scope(self.store,A))
        self.assertEqual(publish(self.store,self.rows)["decision"],"admitted")
        incomplete=[x for x in self.rows if x["label_id"]!="2"]
        self.assertEqual(publish(self.store,incomplete)["decision"],"withheld")
