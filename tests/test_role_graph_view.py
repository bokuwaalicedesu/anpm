"""The native reader shows roles and source spans, never checkpoint text as graph nodes."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import moc_role_projection as model
from moc_role_graph_view import explain,mark_execution
from moc_memory import Projection,Record
from moc_memory_desktop import procedure_storage
from moc_context_links import reference
from moc_request_map import observed


class ReaderGraphView(unittest.TestCase):
    def case(self):
        data=dict(topic="invitation",table=6,anchors=["who invited","who was invited"],
                  q={"who invited":0,"who was invited":1},
                  e={"@0 invited @1":0,"@0 was invited by @1":1})
        reader=Record(model.reader_key(0),model.pack(data),{})
        selector=Record(model.graph_key(6),[model.VERSION,"06"],{})
        link=reference(reader.contract,"evaluate",selector.contract,"role,orientation","span")
        return reader,selector,Projection([reader,selector],[link])

    def test_three_inputs_bind_two_role_codes_and_two_spans(self):
        reader,selector,projection=self.case()
        self.assertIn(reader,projection.contexts.members["People & events"])
        self.assertEqual(reader.parents(3),[0,1,2])
        self.assertEqual(selector.parents(3),[1,2])
        labels=[n.title for n in projection.nodes.values()]
        self.assertNotIn(reader.program[1],labels)
        self.assertIn("Instruction bytes",dict(procedure_storage(selector,None)[0]))
        self.assertEqual(Record(selector.contract,[model.VERSION,"ff"],{}).step_count,0)
        self.assertEqual(Record(selector.contract,[model.VERSION,"09"],{}).step_count,0)

    def test_isolated_root_has_to_certify_an_equivalent_event(self):
        original, selector, _ = self.case()
        forms = model.unpack(original.program)
        old, reviewed = "@0 invited @1", "@0 asked @1 along"
        forms["veto_e"] = [reviewed]
        forms["isolated"] = {reviewed: dict(equivalent=old,extra={})}
        reader = Record(original.contract, model.pack(forms), {})
        link = reference(reader.contract, "evaluate", selector.contract, "role,orientation", "span")
        view = SimpleNamespace(full_projection=Projection([reader,selector],[link]))
        target = SimpleNamespace(view=view,lit=set(),transfers={})
        data = model.parse("Who was invited?\nAnna asked Tom along.")
        row = dict(data,topic="invitation",index=1,question_bit=1,event_bit=0,
                   span=data["spans"][1],answer="Tom",reader_contract_id=reader.key,
                   graph_contract_id=selector.key,isolated_review=True,matched_event=old)
        mark_execution(target, dict(row, matched_event="no longer certified"))
        self.assertFalse(target.transfers)
        mark_execution(target,row)
        self.assertEqual(len(target.transfers),1)
        self.assertIn("Rechecked event",next(iter(target.transfers.values()))["adapter"])
        self.assertIn("Single-question recheck",dict(explain(row)))

    def test_live_call_requires_matching_reader_and_selector(self):
        reader,selector,projection=self.case()
        names=model.parse("Who was invited?\nAnna invited Tom.")
        data=dict(names,index=1,question_bit=1,event_bit=0,span=names["spans"][1],answer="Tom",
                  topic="invitation",reader_contract_id=reader.key,graph_contract_id=selector.key)
        self.assertIn("second name → Tom", dict(explain(data))["Selected text"])
        lesson=SimpleNamespace(view=SimpleNamespace(full_projection=projection),lit=set(),transfers={})
        mark_execution(lesson,dict(data,question_bit=0))
        self.assertFalse(lesson.lit)
        mark_execution(lesson,data)
        self.assertEqual(len(lesson.lit),10)
        self.assertEqual(len(lesson.transfers),1)
        self.assertFalse(explain(dict(data,span=[99,111])))
        stage=dict(name="role_projection",status="ok",details=data)
        self.assertEqual(observed(dict(route="moc",stages=[stage]))["plan"],"Select original name")


if __name__=="__main__":
    unittest.main()
