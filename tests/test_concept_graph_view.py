from types import SimpleNamespace
import unittest

from moc_boundary_curriculum import _contract
from moc_capacity_lesson import bind, handle
from moc_capacity_wording import candidate
from moc_concept_explanation import Request
from moc_concept_graph_view import decode_component


PROMPT = "I have 8 GB of installed RAM. My total peak working set is 12 GB. Would more RAM help?"
PROGRAM = ["read_capacity", "read_requirement", "compare_capacity", "choose_effect_012", "mechanism_paging"]


class ConceptGraphViewTests(unittest.TestCase):
    def test_capacity_dependency_graph_matches_serving_trace(self):
        frame = bind(PROMPT)
        view = decode_component(frame.contract, PROGRAM)
        self.assertEqual([n["id"] for n in view["nodes"]], list(range(5)))
        self.assertEqual([n["op"] for n in view["nodes"]], PROGRAM)
        self.assertIn("Exact fit means extra capacity adds headroom.", view["nodes"][3]["description"])
        run = {}
        events = []
        store = SimpleNamespace(lookup_execution=lambda _: dict(program=PROGRAM))
        self.assertTrue(handle(PROMPT, store, None, run, lambda *args: events.append(args), lambda *a, **kw: None, None, 0))
        recorded = [(source, detail["node"]) for _, _, _, detail in events if "operands" in detail
                    for source in detail["operands"]]
        self.assertEqual([(e["source"], e["target"]) for e in view["edges"]], recorded)
        self.assertNotIn((0, 1), recorded)
        self.assertEqual(view["edges"][-1]["kind"], "control")

    def test_capacity_label_and_mechanism_follow_checkpoint(self):
        frame = bind("I have 12 available desks. The event needs 8 desks in total. Would more desks help?")
        view = decode_component(frame.contract, [*PROGRAM[:3], "choose_effect_022", "mechanism_room"])
        self.assertIn("desks", view["title"])
        self.assertIn("Exact fit means extra capacity is unnecessary", view["nodes"][3]["description"])
        self.assertIn("additional places", view["nodes"][4]["description"])

    def test_wording_is_one_binding_and_hash_is_metadata(self):
        case = candidate("This workload leaves a 22 GB footprint; the computer has 10 GB of RAM fitted. Would upgrading RAM help?")
        self.assertIsNotNone(case)
        for opcode, roles in (("demand_first", "requirement"), ("capacity_first", "capacity")):
            view = decode_component(case.contract, [opcode])
            self.assertEqual([x["op"] for x in view["nodes"]], [opcode])
            self.assertIn(roles, view["nodes"][0]["label"])
            self.assertEqual(view["edges"], [])
            self.assertNotIn(case.shape, str(view["nodes"]))

    def test_boundary_has_one_instruction_and_one_external_target(self):
        contract = _contract(Request("RAM", "who"), "f" * 64)
        target = bind(PROMPT).contract_id
        view = decode_component(contract, ["compare_examples", target])
        self.assertEqual([n["op"] for n in view["nodes"]], ["compare_examples"])
        self.assertNotIn(target, str(view["nodes"]))
        self.assertEqual(view["edges"], [])
        self.assertEqual(view["references"][0]["target"], target)

    def test_invalid_supported_records_never_show_synthetic_steps(self):
        capacity = bind(PROMPT).contract
        wording = dict(domain="capacity_wording", operation="bind_role_order", policy="two-slot-v1",
                       shape="a" * 64, resource="ram", dimension="bytes")
        boundary = _contract(Request("RAM", "who"), "f" * 64)
        for contract, program in (
                (capacity, []), (capacity, [*PROGRAM[:3], "choose_effect_210", PROGRAM[4]]),
                (capacity, [*PROGRAM[:-1], "mechanism_missing"]), (capacity, [123, *PROGRAM[1:]]),
                ({**capacity, "policy": "future"}, PROGRAM), ({**capacity, "dimension": {"bytes": 1}}, PROGRAM),
                (wording, ["unknown_binding"]), ({**wording, "shape": "x"}, ["demand_first"]),
                (boundary, ["compare_examples", "not-a-contract"]),
                ({**boundary, "source": "bad"}, ["compare_examples", "a" * 64])):
            with self.subTest(contract=contract["domain"], program=program), self.assertRaises(ValueError):
                decode_component(contract, program)
        self.assertIsNone(decode_component({"domain": "food_science"}, []))
