import tempfile
import unittest

from moc_admission import ram_admission_store
from moc_capacity_lesson import bind,evaluate,learn


class CapacityTests(unittest.TestCase):
    def test_whole_request_units_and_scope(self):
        q="My total peak working set is 12288 MiB. I have 8 GiB of installed RAM. Would extra RAM help?"
        frame=bind(q)
        self.assertEqual(frame.rank,-1)
        self.assertEqual(frame.show(frame.demand-frame.capacity),"4 GiB")
        for q in (
            "I have 16 GB of installed RAM. Would more RAM help?",
            "I have 16 GB of installed RAM. My total peak working set is 9 Gb. Would more RAM help?",
            "I have 16 GB of installed RAM. My total peak working set is 9 GB. Would more disk space help?",
            "I have 16 GB of installed RAM. The workload needs 17 GB of disk space. Would more RAM help?",
            "I have 16 available pills. The event needs 17 pills in total. Would more pills help?",
            "I have 16 available seats, but need 17. Would more seats help?",
            "I have 16 available seats. The event needs 17 seats in total. Would more seats help? How much?",
        ):
            self.assertIsNone(bind(q),q)

    def test_existential_quantity_assertions_keep_scope_and_polarity(self):
        suffix=" The workload needs 9 GB of RAM in total. Would adding RAM help?"
        first=bind("My PC has 5 GB of usable RAM."+suffix)
        self.assertEqual(bind("There is 5 GB of usable RAM."+suffix),first)
        for text in ("There might be 5 GB of usable RAM.", "There is no 5 GB of usable RAM.",
                     "There is 5 GB of usable RAM or 5 GB extra."):
            self.assertIsNone(bind(text+suffix))
        count=bind("There are 7 available chairs. The event needs 8 chairs in total. Would more chairs help?")
        self.assertEqual(count.rank,-1)

    def test_changed_controls_and_independent_training(self):
        frame=bind("I have 12 available desks. The event needs 15 desks in total. Would more desks help?")
        self.assertEqual(frame.resource,"desks")
        primary=dict(id="first",route="inkling",prompt_rows=10,decode_rows=4,answer="More desks could help.",
                     finish_reason="eos")
        normal=["HELP","B","A","C","C","B","A","UNKNOWN","C","A"]
        def run_sequence(vals):
            responses=iter(enumerate(vals))
            def call(*args,**kwargs):
                if "answer_choices" not in kwargs:
                    return {**primary,"id":"unresolved-retry","answer":"Unable to decide."}
                i,answer=next(responses)
                return {**primary,"id":"probe"+str(i),"answer":answer}
            return learn(frame,"would it help?",primary,call,None,[])
        graph=run_sequence(normal)
        self.assertEqual(evaluate(frame,graph)[0:2],("SHORTAGE","3 desks"))
        self.assertIn("additional places",evaluate(frame,graph)[-1])
        with tempfile.TemporaryDirectory() as d:
            ram_admission_store(d).admit(frame.contract,graph,dict(teacher_request_id="first"))
            self.assertEqual(ram_admission_store(d).lookup_execution(frame.contract)["program"],graph)
        for index,bad in ((0,"UNKNOWN"),(1,"A"),(4,"B"),(7,"HELP"),(9,"B")):
            wrong=normal[:]
            wrong[index]=bad
            with self.assertRaises(ValueError):
                run_sequence(wrong)

    def test_malformed_branch_never_executes(self):
        frame=bind("I have 9 available seats. The event needs 9 seats in total. Would more seats help?")
        with self.assertRaises(ValueError):
            evaluate(frame,["bogus"])
        with self.assertRaises(ValueError):
            evaluate(frame,["read_capacity","read_requirement","compare_capacity","choose_effect_987","mechanism_room"])

class CapacityWordingTests(unittest.TestCase):
    def test_verified_construction_rebinds_only_the_two_measures(self):
        from moc_capacity_wording import candidate
        base="The job's peak resident footprint comes to 22 GB. My machine is fitted with 10 GB of RAM. Would an upgrade help?"
        first=candidate(base)
        self.assertIsNotNone(first)
        second=candidate(base.replace("22 GB","4 GiB").replace("10 GB","4096 MiB"))
        self.assertEqual(first.contract,second.contract)
        self.assertEqual(second.bound(False).rank,0)
        for q in (base.replace("RAM","VRAM"),base.replace("comes to","does not come to"),
                  base.replace("22 GB","five gigabytes"),base.replace("10 GB","10 GB or 32 GB")):
            self.assertIsNone(candidate(q))
        changed=candidate(base.replace("footprint","reservation"))
        self.assertNotEqual(first.contract,changed.contract)

    def test_independent_roles_and_missing_input_controls(self):
        from moc_capacity_wording import candidate,learn_roles
        case=candidate("Job demand reaches 22 GB. The machine holds 10 GB of RAM. Would an upgrade help?")
        primary=dict(id="original",route="inkling",prompt_rows=10,decode_rows=7,
                     finish_reason="eos",answer="The 12 GB shortfall can cause paging.")
        program=["read_capacity","read_requirement","compare_capacity","choose_effect_012","mechanism_paging"]
        values=["B","A","A","C","A","A","C","C","A"]
        def apply(seq):
            votes=iter(enumerate(seq))
            def teacher(q,*args,**kwargs):
                if not kwargs.get("answer_choices"):
                    return {**primary,"id":"reasoned","answer":"Unable to determine."}
                i,v=next(votes)
                return {**primary,"id":str(i),"answer":v}
            seen=[]
            return learn_roles(case,program,primary,teacher,None,seen)
        self.assertEqual(apply(values),["demand_first"])
        for i,bad in ((1,"B"),(5,"C"),(6,"B"),(8,"C")):
            wrong=values[:]
            wrong[i]=bad
            with self.assertRaises(ValueError):
                apply(wrong)

    def test_count_construction_does_not_depend_on_memory_nouns(self):
        from moc_capacity_wording import candidate
        first=candidate("The hall offers 14 seats. Our event calls for 28 seats. Would more seats help?")
        self.assertEqual(first.resource,"seats")
        edited=candidate("The hall offers 44 seats. Our event calls for 28 seats. Would more seats help?")
        self.assertEqual(first.contract,edited.contract)
        self.assertGreater(edited.bound(True).rank,0)
        self.assertNotEqual(first.contract,candidate(
            "The hall offers 14 desks. Our event calls for 28 desks. Would more desks help?").contract)
