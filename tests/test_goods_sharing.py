import ast
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_goods_apps import context, link, Spec
from moc_goods_graph_view import decode_component
from moc_goods_ir import (ARG0,ARG1,ADD,DIV,MUL,REF_BASE,compile_actions,compile_function,decode_integer,
                          expressions,source_assignments)
from moc_goods_sharing import describe_program, iter_candidates, rewrite_program, verify_program


def record(code):
    return ["e"*64,code.hex()]


class SharedArithmeticTests(unittest.TestCase):
    def setUp(self):
        self.old=record(compile_function("economics","def levy(net,bps):\n rate=(net*bps+5000)//10000\n return rate,net+rate"))
        self.contract=context("economics")
        self.new=rewrite_program(self.contract,self.old)

    def test_competing_candidates_preserve_ordered_outputs_and_source(self):
        plans=list(iter_candidates(self.contract,self.old))
        self.assertEqual([describe_program(self.contract,p)["code_bytes"] for _,p in plans],[14,18,22])
        for _,p in plans:
            self.assertTrue(verify_program(self.contract,self.old,p))
            self.assertTrue(verify_program(self.contract,p,self.old))
            self.assertFalse(verify_program(self.contract,p,["0"*64,self.old[1]]))
            for a,b in ((0,0),(1,5000),(3,5000),(999999,777),(234,10000)):
                self.assertEqual(expressions(bytes.fromhex(p[1]),(a,b),2),expressions(bytes.fromhex(self.old[1]),(a,b),2))
        swapped=record(compile_function("economics","def levy(net,bps):\n tax=(net*bps+5000)//10000\n return net+tax,tax"))
        self.assertFalse(verify_program(self.contract,self.old,swapped))
        self.assertIsNone(rewrite_program(self.contract,self.new))

    def test_legitimate_repeated_pure_subtree_in_non_tax_code(self):
        ctx=context("math")
        old=record(compile_function("math","def extend(a,b):\n s=a+b\n return s*s"))
        new=rewrite_program(ctx,old)
        code=bytes.fromhex(new[1])
        self.assertEqual(describe_program(ctx,new)["references"],1)
        self.assertEqual(expressions(code,(9,6),1),(225,))
        statements=source_assignments(code,("a","b"),("result",))
        self.assertEqual(len(statements),2)
        temp,value=statements[0]
        self.assertEqual(value,"(a + b)")
        self.assertEqual(statements[1],("result",f"({temp} * {temp})"))
        reversed_operands=record(compile_function("math","def extend(a,b):\n return (a-b)*(b-a)"))
        self.assertIsNone(rewrite_program(ctx,reversed_operands))

    def test_dense_existing_dag_keeps_references_and_only_visits_physical_terms(self):
        from moc_goods_sharing import _serialize, _signatures
        # Four doublings reference their earlier operand rather than copying it.
        depth=4
        first=bytes([ADD])*depth+bytes([MUL,ARG0,ARG1])+bytes(REF_BASE+i for i in reversed(range(1,depth+1)))
        old=record(first+bytes([ADD,MUL,ARG0,ARG1,REF_BASE]))
        graph=decode_integer(bytes.fromhex(old[1]),2)
        keys=_signatures(graph,{})
        class Terms(dict):
            reads=0
            def __getitem__(self,key):
                self.reads+=1
                return super().__getitem__(key)
        terms=Terms((n.offset,n) for n in graph.terms)
        compact=_serialize(graph,terms,keys,{keys[depth]},len(bytes.fromhex(old[1])))
        self.assertLessEqual(terms.reads,len(graph.terms))
        revised=decode_integer(compact,2)
        self.assertEqual(revised.references,graph.references+1)
        plans=list(iter_candidates(self.contract,old))
        self.assertEqual([p[1] for _,p in plans],[compact.hex()])
        self.assertTrue(verify_program(self.contract,old,plans[0][1]))
        self.assertEqual(list(iter_candidates(self.contract,plans[0][1])),[])

    def test_later_reference_into_newly_shared_parent_still_resolves(self):
        # The second root's final reference points inside a parent that sleep can
        # replace entirely. That inner operand must still have a real producer.
        tree=bytes([MUL,ADD,ARG0,ARG1,ARG0])
        old=record(tree+bytes([ADD])+tree+bytes([REF_BASE+7]))
        for _,candidate in iter_candidates(self.contract,old):
            self.assertTrue(verify_program(self.contract,old,candidate))
        revised=rewrite_program(self.contract,old)
        self.assertEqual(describe_program(self.contract,revised)["references"],2)
        self.assertEqual(expressions(bytes.fromhex(revised[1]),(4,5),2),(36,45))

    def test_real_producer_drives_visual_edge_and_lowered_python(self):
        g=decode_component(self.contract,self.new)
        self.assertEqual((len(g["nodes"]),len(g["edges"])),(10,10))
        edge,=[e for e in g["edges"] if e["kind"]=="shared"]
        self.assertEqual((g["nodes"][edge["source"]]["op"],g["nodes"][edge["target"]]["op"]),("floor_divide","add"))
        self.assertEqual((edge["operand_side"],edge["producer_offset"],edge["offset"]),("right",0,13))
        components={"math":(compile_function("math","def extend(a,b):\n return a*b"),{}),
            "economics":(bytes.fromhex(self.new[1]),{}),"python":(compile_actions("ARGS PARSE ARITY NATURAL APPLY LABEL"),{})}
        source,_,_=link(Spec("linen",725,("total","tax")),components)
        ops=[n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FloorDiv)]
        self.assertEqual(len(ops),1)
        self.assertIn("total = (subtotal + tax)",source)

    def test_reference_verifier_rejects_forward_cycle_operand_or_literal_payload_target(self):
        for code in (bytes([REF_BASE]), bytes([ADD,ARG0,REF_BASE]), bytes([ADD,ARG0,REF_BASE+1]),
                     bytes([MUL,2,0,1,REF_BASE+3]),bytes([DIV,ARG0,ARG1]),bytes([7])):
            with self.subTest(code=code), self.assertRaises(ValueError):
                decode_integer(code,1)
        # Compact repeated squaring cannot exceed the expansion bound of the original ABI.
        bomb=bytes([MUL])*10+bytes([ADD,ARG0,ARG1])+bytes(REF_BASE+i for i in reversed(range(1,11)))
        with self.assertRaises(ValueError):
            decode_integer(bomb,1)
