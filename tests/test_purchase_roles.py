"""Synthetic signed frames isolate the role binder from teacher and evaluator wording."""
from fractions import Fraction
import unittest

from moc_purchase_roles import Reader,_item_relation,same_name
from moc_receipt_algebra import encode

def fixture():
    program=("divide",("subtract",("v3",),("multiply",("v0",),("v2",))),("v1",))
    # A tiny test notation makes the subject, unit and requested item explicit.
    # Different prices use the shipped numerical graph interpreter.
    return Reader(dict(graph_key={"version":"test"},code=encode(program).hex(),
        operand_order=("known_quantity","unknown_quantity","known_unit_price","total"),
        relations=[[3,[2,0],{"1":"of"}]],sentences=[
            ["s1",False,["bill","$","@T"]],
            ["s2",False,["entries","@Q0","@I0","and","@Q1","@I1"]],
            ["s3",False,["unit","@C","$","@P"]],
            ["s4",True,["read","@D"]],
        ]))

class PurchaseRoles(unittest.TestCase):
    def test_signed_multiword_actor_keeps_every_word(self):
        from moc_purchase_roles import tokens
        model = fixture().model | {"actors_exact":["Their ensemble"]}
        reader = Reader(model)
        self.assertTrue(reader.accept_actor(tokens("their Ensemble"), "their Ensemble"))
        for other in ("their choir","his ensemble","not their ensemble"):
            self.assertFalse(reader.accept_actor(tokens(other),other))

    def test_roles_and_currency_offsets(self):
        p="Read bell? Entries 2 maps and five bells. Bill $42.00. Unit map $3.50."
        result=fixture().read(p)
        self.assertIsNotNone(result)
        self.assertEqual(result[0],700)
        for span in result[1]["ports"].values():self.assertEqual(span["text"],p[span["start"]:span["end"]])
        self.assertEqual(result[1]["ports"]["known_quantity"]["value"],2)
        self.assertEqual(result[1]["ports"]["unknown_quantity"]["value"],5)
        self.assertEqual(result[1]["ports"]["total"]["value"],"42.00")

    def test_owner_switch_changes_result(self):
        reg=fixture()
        q="Bill $42.00. Entries 2 maps and 5 bells. Unit bell $3.50. Read map?"
        self.assertEqual(reg.read(q)[0],1225)
        self.assertIsNone(reg.read(q.replace("Read map","Read bell")))

    def test_opaque_qualifiers_do_not_disappear(self):
        reg=fixture()
        q="Bill $42.00. Entries 2 maps and 5 bells. Unit map $3.50. Read bell?"
        for query in (q+" Shipping is extra.",q.replace("2 maps","2 maps and brushes"),
                   q.replace("Unit map","Combined maps"), q.replace("5 bells","0 bells"),q.replace("$42.00","$4.00")):
            with self.subTest(query=query):self.assertIsNone(reg.read(query))

    def test_nominal_permutation_needs_evidence(self):
        r=_item_relation("packs of rice","rice pack")
        self.assertIsNotNone(r)
        self.assertTrue(same_name("tubes of paint","paint tube",[r]))
        self.assertFalse(same_name("tubes of paint","solvent tube",[r]))
        self.assertFalse(same_name("tubes of paint","paint tube",[]))

    def test_equal_counts_still_require_distinct_owners(self):
        q="Bill $42.00. Entries four maps and four bells. Unit map $3.50. Read bell?"
        self.assertEqual(fixture().read(q)[0],700)
        self.assertIsNone(fixture().read(q.replace("four bells","four maps")))

class SignedActorTests(unittest.TestCase):
    def test_repeated_actors_and_restrictions(self):
        base=fixture().model.copy()
        base["sentences"]=[
            ["s1",False,["@Sbuyer","paid","$","@T"]],
            ["s2",False,["@Sbuyer","bought","@Q0","@I0","and","@Q1","@I1"]],
            *base["sentences"][2:],
        ]
        base["actors_exact"]=["I","Jules"]
        r=Reader(base)
        q="Keira paid $42.00. Keira bought two maps and five bells. Unit map $3.50. Read bell?"
        self.assertEqual(r.read(q)[0],700)
        for new in (q.replace("Keira bought","Jules bought"),
                    q.replace("Keira bought","Keira never bought"),q.replace("Keira","Neither")):
            with self.subTest(query=new):self.assertIsNone(r.read(new))

class ReleaseTests(unittest.TestCase):
    def test_unrepresentable_new_source_retains_the_previous_reader(self):
        from base64 import b85encode
        from hashlib import sha256
        import json,tempfile,zlib
        from pathlib import Path
        from moc_purchase_roles import publish,lookup
        from moc_receipt_equation import VERSION
        from moc_ram import RamAdmissions
        model=fixture().model;dependency={"domain":"basic_economics","operation":"solve_two_item_receipt","policy":"unit-test"}
        frame={"known":0,"asked":1,"program":model["code"]}
        payload=b85encode(zlib.compress(json.dumps(frame).encode())).decode()
        def example(q):
            def loc(word,val=None):
                a=q.index(word);span=dict(start=a,end=a+len(word),text=word)
                return span if val is None else span|dict(value=val)
            return dict(qualified=True,prompt=q,source_id=sha256(q.encode()).hexdigest(),teacher_id="test-teacher",evidence=["test"],
                goal="unknown_unit_price",scope="two_line_no_adjustments",cents=700,graph_key=dependency,
                ports=dict(total=loc("$42.00","42.00"),known_quantity=loc("two",2),known_unit_price=loc("$3.50","3.50"),unknown_quantity=loc("five",5)),
                items=dict(known=dict(quantity=loc("maps"),unit_price=loc("map $")|dict(end=q.index("map $")+3,text="map")),
                           unknown=dict(quantity=loc("bells"),goal=loc("bell?")|dict(end=q.index("bell?")+4,text="bell"))))
        base="Bill $42.00. Entries two maps and five bells. Unit map $3.50. Read bell?"
        with tempfile.TemporaryDirectory() as temp:
            st=RamAdmissions(Path(temp));st.admit(dependency,[VERSION,payload],{"teacher_request_id":"test"})
            good=example(base);bad=example(base+" Another document is attached.")
            first=publish(st,[good],[])
            self.assertEqual(first["decision"],"admitted",first)
            second=publish(st,[bad],[bad["prompt"]])
            self.assertEqual(first["generation"],second["generation"])
            supplement=st.path/"purchase-role-evidence"/"qualification-0.controls.json"
            self.assertEqual(json.loads(supplement.read_bytes()),[bad["prompt"]])
            self.assertEqual(second["decision"],"verified",second)
            self.assertIn(bad["source_id"],second["withheld"])
            self.assertEqual(lookup(RamAdmissions(Path(temp)),base)[0],700)
            self.assertIsNone(lookup(st,bad["prompt"]))

class ReducedNames(unittest.TestCase):
    def test_receipt_head_requires_two_witnesses_and_cannot_change_units(self):
        from moc_purchase_roles import _signed_head
        evidence={"kind":"known","relation":"unique_head","source":"jars of honey","target":"jar","evidence":["verified-reference","ambiguous-even-when-arithmetic-matches"]}
        proof=_signed_head({'referents':[evidence]},'known','jars of honey','jar')
        self.assertIsNotNone(proof)
        self.assertIsNone(_signed_head({'referents':[evidence|{"evidence":["only-nomination"]}]},'known','jars of honey','jar'))
        self.assertIsNone(_signed_head({'referents':[evidence|{"target":"honey"}]},'known','jars of honey','honey'))
        self.assertTrue(same_name('jars of jam','jar',[proof]))
        self.assertTrue(same_name('jars of paint','jar',[proof]))

class InvalidStorage(unittest.TestCase):
    def test_bad_generation_and_corrupt_compression_defer(self):
        from moc_purchase_roles import key,lookup,VERSION
        class Store:
            def __init__(self,entry):self.entry=entry
            def lookup_execution(self,contract):return self.entry if contract==key() else None
        for record in (["wrong"],{"program":["unsupported","body"]},{"program":[VERSION,"XXXX"]},{"program":[VERSION,None]}):
            with self.subTest(value=str(record)):self.assertIsNone(lookup(Store(record),"What did it cost?"))

    def test_packed_count_marker_requires_named_item(self):
        import json,zlib
        from base64 import b85encode
        from moc_purchase_roles import decode
        model=fixture().model.copy()
        model["dependency"]="0"*64
        model["sentences"]=[["source",False,["@Q0","orphaned"]]]
        payload=b85encode(zlib.compress(json.dumps(model).encode())).decode()
        with self.assertRaisesRegex(ValueError,"Unclosed purchase-role"):
            decode(payload)

    def test_missing_or_wrong_graph_defer(self):
        from base64 import b85encode
        from hashlib import sha256
        import json,zlib
        from moc_purchase_roles import key,lookup,VERSION
        from moc_receipt_equation import VERSION as EQUATION
        model=fixture().model.copy();frame=b85encode(zlib.compress(json.dumps({"known":0,"asked":1,"program":"00"}).encode())).decode()
        model["dependency"]=sha256(frame.encode()).hexdigest()
        payload=b85encode(zlib.compress(json.dumps(model).encode())).decode()
        class Store:
            def __init__(self,graph):self.graph=graph
            def lookup_execution(self,contract):
                if contract==key():return {"program":[VERSION,payload]}
                if contract==model["graph_key"]:return self.graph
                return None
        for rec in (None,{"program":[EQUATION,frame]}):
            self.assertIsNone(lookup(Store(rec),"Bill $42.00. Entries 2 maps and 5 bells. Unit map $3.50. Read bell?"))
