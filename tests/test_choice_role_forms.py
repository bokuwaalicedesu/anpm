from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_choice_role_forms import admit_form, lookup_form, number_spans
from moc_ram import RamAdmissions
from moc_repeated_choices import CONTRACT, graph, handle


QUESTION = "There are three measures. Pick one of four tones in each, allowing repeats. How many riffs?"
EVIDENCE = {"teacher_request_id":"native-fixture", "proof":"independent changed-input checks",
            "teacher_equation":"choices ** slots", "teacher_answer_sha256":"2" * 64}


def teach_graph(store):
    g = graph()
    store.admit(CONTRACT, [n["op"] for n in g["nodes"]], EVIDENCE, graph=g)


def serve(prompt, store):
    run = {}
    ok = handle(prompt, store, run, lambda *args: None, lambda *args, **kw: None)
    return run if ok else None


class ChoiceRoleForms(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.store = RamAdmissions(self.path)
        self.slots, _, self.choices = number_spans(QUESTION)

    def admit(self):
        teach_graph(self.store)
        return admit_form(self.store, QUESTION, self.choices, self.slots, EVIDENCE)

    def test_reopened_role_order_and_current_values(self):
        self.assertIsNone(serve(QUESTION, self.store))
        result = self.admit()
        source = "HOW MANY RIFFS? There are 4 measures. Pick one of twenty-one tones in each, allowing repeats."
        run = serve(source, RamAdmissions(self.path))
        self.assertEqual(run["answer"], str(21**4))
        self.assertEqual(run["router_binding"]["rule_id"], result["contract_id"])
        self.assertEqual(run["router_binding"]["choices"]["source"], "twenty-one")
        self.assertEqual(run["router_binding"]["slots"]["source"], "4")
        self.assertEqual(len(list((self.path / "context-links").glob("*.acl"))), 1)
        self.assertEqual(admit_form(self.store, QUESTION, self.choices, self.slots, EVIDENCE)["decision"], "verified")

    def test_guards_remain_grounded_and_whole_request_must_match(self):
        self.admit()
        for changed in (
                QUESTION.replace("allowing repeats", "excluding repeats"),
                QUESTION.replace("one of", "two of"),
                QUESTION.replace("in each", "in at most one"),
                QUESTION.replace("allowing repeats", "with a different set of tones in the last measure"),
                QUESTION + " Only the first measure can use the first tone.",
                QUESTION.replace("four", "zero"), QUESTION.replace("four", "thirty-three"),
                QUESTION.replace("four", "-4"), QUESTION.replace("three", "3.4"),
                QUESTION.replace("three", "03"), QUESTION.replace("four", "5" * 4000)):
            self.assertIsNone(serve(changed, self.store),changed)

    def test_pinned_agreement_and_conflicting_role_labels(self):
        teach_graph(self.store)
        receipt = {**EVIDENCE, "fixed_roles": ["slots"]}
        form = admit_form(self.store, QUESTION, self.choices, self.slots, receipt)
        self.assertIsNone(serve(QUESTION.replace("three", "six"), self.store))
        self.assertEqual(serve(QUESTION.replace("four", "six"), self.store)["answer"], "216")
        with self.assertRaises(ValueError):
            admit_form(self.store, QUESTION, self.slots, self.choices, EVIDENCE)
        with self.assertRaises(ValueError):
            admit_form(self.store, QUESTION, {**self.choices, "value":6}, self.slots, EVIDENCE)
        self.assertEqual(serve(QUESTION, self.store)["router_binding"]["rule_id"], form["contract_id"])

    def test_qualified_named_alternatives(self):
        source = "At three ordered stops select fire or ice, independently each time. How many tunes?"
        value = "fire or ice"
        start = source.index(value)
        choices = dict(kind="enumeration", start=start, end=start+len(value), text=value,
                       value=2, items=["fire", "ice"])
        n, = number_spans(source)
        teach_graph(self.store)
        admit_form(self.store, source, choices, n, EVIDENCE)
        self.assertEqual(serve(source.replace("three", "eight"), self.store)["answer"], "256")
        self.assertIsNone(serve(source.replace("fire or ice", "fire and ice"), self.store))
        with self.assertRaises(ValueError):
            admit_form(self.store, source, {**choices, "items":["fire","fire"]}, n, EVIDENCE)

    def test_missing_calculation_or_incompatible_input_refuses(self):
        with self.assertRaises(ValueError):
            admit_form(self.store, QUESTION, self.choices, self.slots, EVIDENCE)
        teach_graph(self.store)
        with self.assertRaises(ValueError):
            admit_form(self.store, QUESTION, self.choices, self.slots, {})
        self.assertIsNone(lookup_form(self.store, QUESTION))

    def test_rejected_new_form_publishes_no_record_on_disk(self):
        teach_graph(self.store)
        before = list(self.path.glob("*.apm"))
        with self.assertRaisesRegex(ValueError, "dependent role"):
            admit_form(self.store, QUESTION, self.choices, self.slots, {
                **EVIDENCE, "dependent_roles":["slots"], "fixed_roles":[]})
        self.assertEqual(list(self.path.glob("*.apm")), before)
        reopened = RamAdmissions(self.path)
        self.assertIsNone(lookup_form(reopened, QUESTION))
        self.assertIsNone(serve(QUESTION.replace("three", "six"), reopened))

    def test_partial_guarded_publication_is_recoverable(self):
        teach_graph(self.store)
        persist = self.store.admit
        def fail_for_base(contract, *args, **kwargs):
            if contract["operation"] == "bind_ordered_choice_roles":
                raise OSError("interrupted before base publication")
            return persist(contract, *args, **kwargs)
        with patch.object(self.store, "admit", side_effect=fail_for_base):
            with self.assertRaisesRegex(OSError, "interrupted"):
                admit_form(self.store, QUESTION, self.choices, self.slots, {
                    **EVIDENCE, "fixed_roles":["slots"], "dependent_roles":["slots"]})
        reopened = RamAdmissions(self.path)
        self.assertIsNone(lookup_form(reopened, QUESTION))
        # An older retry may lack the newer dependency, but cannot erase its checkpoint.
        admit_form(reopened, QUESTION, self.choices, self.slots, EVIDENCE)
        self.assertEqual(serve(QUESTION, RamAdmissions(self.path))["answer"], "64")
        self.assertIsNone(serve(QUESTION.replace("three", "six"), RamAdmissions(self.path)))

    def test_published_dependency_is_monotonic_and_history_retained(self):
        from moc_packed_index import PackedIndex
        original = self.admit()
        checkpoint = self.path / (original["contract_id"] + ".apm")
        previous = checkpoint.read_bytes()
        mutation = QUESTION.replace("three", "six")
        self.assertEqual(serve(mutation,self.store)["answer"], str(4**6))
        evidence = {**EVIDENCE, "teacher_request_id":"new", "fixed_roles":["slots"],"dependent_roles":["slots"]}
        change = admit_form(self.store, QUESTION, self.choices, self.slots, evidence)
        self.assertEqual(change["tightened"], {"slots":3})
        self.assertEqual(previous,checkpoint.read_bytes())
        for reader in (RamAdmissions(self.path), PackedIndex(self.store)):
            self.assertIsNone(serve(mutation,reader))
            self.assertEqual(serve(QUESTION.replace("four","five"),reader)["answer"], "125")
        # A stale worker replaying its older broader receipt cannot remove a guard.
        admit_form(self.store, QUESTION, self.choices, self.slots, EVIDENCE)
        self.assertIsNone(serve(mutation, self.store))

    def test_finite_arithmetic_requalification_never_overrides_source_agreement(self):
        teach_graph(self.store)
        initial = {**EVIDENCE, "fixed_roles":["choices"]}
        admit_form(self.store, QUESTION,self.choices,self.slots,initial)
        proof = {"choices":[{"value":v,"teacher_id":f"e{v}","expected":v**3,"observed":v**3}
                            for v in (2, 5)]}
        admit_form(self.store, QUESTION,self.choices,self.slots,{**EVIDENCE,"requalified_values":proof})
        for v in (2,5):
            self.assertEqual(int(serve(QUESTION.replace("four",str(v)),self.store)["answer"]), v**3)
        self.assertIsNone(serve(QUESTION.replace("four","seven"),self.store))
        admit_form(self.store, QUESTION,self.choices,self.slots,{**initial,"dependent_roles":["choices"]})
        self.assertIsNone(serve(QUESTION.replace("four","five"),RamAdmissions(self.path)))

    def test_garbage_or_colliding_proofs_do_not_expand_existing_permission(self):
        teach_graph(self.store)
        admit_form(self.store, QUESTION,self.choices,self.slots,{**EVIDENCE,"fixed_roles":["slots"]})
        invalid = {"slots":[{"value":v,"teacher_id":"same","expected":4**v,"observed":4**v} for v in (2,5)]}
        with self.assertRaises(ValueError):
            admit_form(self.store,QUESTION,self.choices,self.slots,{**EVIDENCE,"requalified_values":invalid})
        self.assertIsNone(serve(QUESTION.replace("three", "five"),self.store))

    def test_symbolic_independence_with_four_witnesses_can_release_arithmetic_pin(self):
        teach_graph(self.store)
        initial = {**EVIDENCE,"fixed_roles":["choices"]}
        parent=admit_form(self.store, QUESTION,self.choices,self.slots,initial)
        def witness(n):
            return {"value":n,"expected":n**3,"observed":n**3,"teacher_id":f"native-{n}"}
        proof={"target_contract_id":parent["target_contract_id"],"source_form_id":parent["contract_id"],
               "source_choices":4,"source_slots":3,"source_clause":"Pick one of four tones in each",
               "symbolic_request_id":"independent-judgment","source_independent":True,
               "no_secondary_dependency":True,"contrasts":["reversal","replacement"],
               "witnesses":[witness(n) for n in [2,5,7,8]],"heldback_value":8}
        changed=QUESTION.replace("four","twelve").replace("three","two")
        self.assertIsNone(serve(changed,self.store))
        for override in ({"heldback_value":7},{"source_clause":"There are three measures"},
                         {"target_contract_id":"invalid"},{"witnesses":[witness(n) for n in [2,5,5,8]]},
                         {"contrasts":["reversal","reversal"]},{"source_independent":False}):
            with self.assertRaises(ValueError):
                admit_form(self.store,QUESTION,self.choices,self.slots,{**EVIDENCE,"variable_roles":{"choices":{**proof,**override}}})
        self.assertIsNone(serve(changed,self.store))
        release=admit_form(self.store,QUESTION,self.choices,self.slots,{**EVIDENCE,"variable_roles":{"choices":proof}})
        self.assertEqual(release["variable"],["choices"])
        self.assertEqual(serve(changed,RamAdmissions(self.path))["answer"],"144")
        admit_form(self.store,QUESTION,self.choices,self.slots,{**initial,"dependent_roles":["choices"]})
        self.assertIsNone(serve(changed,RamAdmissions(self.path)))
