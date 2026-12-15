"""Use two independently synthesized quantity programs with the unchanged admitted goods graph."""
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import ModuleType
import unittest
from unittest.mock import patch

from moc_client import TEACHER_BLOCKED, ask_moc
from moc_induced_program import synthesize
from moc_induced_route import bind, count_mention
from moc_portable_answers import offline_answer
from moc_portable_server import create_server
from moc_portable_teaching import submit_lesson
from moc_ram import RamAdmissions, encode


def record(aliases,factor,offset):
    f=lambda x: factor*x+offset
    blob,_=synthesize([(x,f(x)) for x in (1,3,6)],[(x,f(x)) for x in (2,8)],minimum=0,maximum=10)
    contract={"domain":"fixture","operation":aliases[0],"version":1}
    return {"id":sha256(encode(contract)).hexdigest(),"aliases":aliases,"program":blob,
            "domain":[0,10],"input_port":"pack_count","output_port":"quantity",
            "source_id":sha256(aliases[0].encode()).hexdigest(),"contract":contract}


class InducedRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp=self.enterContext(TemporaryDirectory())
        self.store=RamAdmissions(Path(self.temp)/"db")
        self.rows=[record(["drim","drims"],5,0),record(["hoop","hoops"],3,1)]
        # Isolate the active-records contract. All execution uses the real synthesis,
        # RAM graph admission, port planner, public desktop route and HTTP service.
        catalog=ModuleType("moc_induced_teaching")
        catalog.active_records=lambda store:self.rows
        self.enterContext(patch.dict(sys.modules,moc_induced_teaching=catalog))
        self.enterContext(patch.dict("os.environ",ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off",
                                    ANPM_TEACHING_SERVER_TOKEN=""))
        key=TEACHER_BLOCKED.set(True)
        self.addCleanup(TEACHER_BLOCKED.reset,key)

    def subtotal(self):
        x=submit_lesson(self.store,"line_subtotal","arithmetic",
                         {"implementation":"def extend(a,b):\n return a*b"},
                         {"id":"fixture","teacher_identity":{"model":"fixture","adapter":"supplied"},"finish_reason":"eos"})
        self.assertEqual(x["status"],"admitted")

    def test_different_generated_programs_and_aliases_compose_from_both_word_orders(self):
        self.subtotal()
        questions=(("How much do 4 drims cost at $2.15 per item?",0,20,4300),
                   ("At $1.75 each, what is the total for 4 hoops?",1,13,2275))
        for prompt,which,quantity,cents in questions:
            r=offline_answer(self.store,prompt)
            self.assertEqual(r["outputs"],{"quantity":quantity,"subtotal_cents":cents})
            self.assertEqual(r["pathways"][0]["graph_id"],self.rows[which]["id"])
            self.assertEqual(r["pathways"][0]["source_id"],self.rows[which]["source_id"])
            self.assertEqual(r["pathways"][1]["inputs"]["quantity"],quantity)
            self.assertEqual(r["connections"],[{"from":self.rows[which]["id"],"to":r["pathways"][1]["graph_id"],
                                                 "port":"quantity","value":quantity}])
            actual=ask_moc(prompt,admissions_path=self.store,save=False)
            self.assertEqual(actual["portable_composition"],r)
            self.assertEqual(actual["foreground_teacher_calls"],[])

    def test_missing_consumer_duplicate_alias_and_out_of_domain_never_execute(self):
        q="What is the total cost of 3 hoops at $1.90 per unit?"
        with patch("moc_induced_program.evaluate",side_effect=AssertionError("partial execution")):
            self.assertIn("Missing verified",offline_answer(self.store,q)["reason"])
            self.subtotal()
            self.rows[0]["aliases"].append("hoops")
            for prompt in (q,"At $1.30 each, what is the total for 11 drims?"):
                r=offline_answer(self.store,prompt)
                self.assertEqual((r["status"],r["pathways"],r["connections"]),("deferred",[],[]))

    def test_standalone_count_and_scope_controls(self):
        self.assertEqual(count_mention("How many items are in 2 hoops?"),(2,"hoops"))
        r=offline_answer(self.store,"Count the items in 1 hoop.")
        self.assertEqual(r["outputs"],{"quantity":4})
        self.assertEqual(r["connections"],[])
        self.subtotal()
        for q in ("How much do 4 drims or hoops cost at $2 per unit?", "What is the total for -2 hoops at $1 each?",
                  "How much do 4 drims cost at $2 per box?", "How much do 4 drims cost at $2 per item plus fees?",
                  "At $1 each, what is the total for 2 drims excluding one?",
                  "What is the cost of 2 things at $5 per unit?", "Do not count the items in 4 hoops."):
            self.assertEqual(offline_answer(self.store,q)["status"],"deferred",q)

    def test_tax_route_does_not_override_a_known_compound_unit(self):
        self.subtotal()
        proposal={"implementation":"def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax"}
        submit_lesson(self.store,"exclusive_tax","tax",proposal,
                      {"id":"fixture-tax","teacher_identity":{"model":"fixture","adapter":"supplied"},"finish_reason":"eos"})
        priced="What is the total for 4 {} at $1.50 each with 10% sales tax?"
        self.assertEqual(offline_answer(self.store,priced.format("shirts"))["outputs"]["total_cents"],660)
        for term in ("drims","drims excluding one"):
            self.assertEqual(offline_answer(self.store,priced.format(term))["status"],"deferred")

    def test_real_http_server_uses_induced_port_connection(self):
        # An in-process Python mock cannot furnish the native host's catalog.
        # Use a disposable copy of a real admitted graph and its verified evidence.
        source = Path(__file__).resolve().parents[1] / "docs/experiments/2026-12-13-topic-distillation/phase2/fix/after-store"
        isolated = shutil.copytree(source, Path(self.temp) / "native-http")
        with create_server(isolated,port=0) as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            c=HTTPConnection("127.0.0.1",server.server_port,timeout=4)
            try:
                c.request("POST","/v1/ask",json.dumps({"prompt":"How much do 3 velnits cost at $0.25 per item?"}),
                          {"Content-Type":"application/json"})
                result=json.loads(c.getresponse().read())
                self.assertEqual(result["outputs"],{"quantity":25,"subtotal_cents":625})
                self.assertEqual(result["teacher_calls"],0)
                self.assertEqual(result["pathways"][1]["inputs"]["quantity"],25)
            finally:
                c.close()
                server.shutdown()
                thread.join()
