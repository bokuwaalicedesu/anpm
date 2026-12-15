"""Offline evidence export and relocation on separate temporary stores."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import moc_induced_teaching as teaching
import moc_induced_transfer as transfer
from moc_induced_program import evaluate
from moc_portable_teaching import submit_lesson
from moc_ram import RamAdmissions
from moc_teaching_loop import _where

IDENTITY = {"model":"offline fixture","adapter":"http","revision":None,"endpoint_sha256":"c"*64}
LESSON = "Each batch contains two pegs. For orders of batches, add three pegs once per order."


def fake(messages, *, response_schema, max_tokens):
    answer = {}
    question = messages[-1]["content"]
    if "rule" in response_schema["properties"]:
        answer=dict(rule="uniform",per_unit_quote="two pegs",once_per_order_quote="three pegs")
    for key in response_schema["properties"]:
        if key in answer:
            continue
        if key == "port":
            answer[key] = "quantity"
            continue
        number = int(key.split("_")[1])
        if key.startswith("value_"):
            answer[key] = 2*number + 3
        elif key.startswith("surface_"):
            answer[key] = f"{number} " + ("batch" if number == 1 else "batches")
        else:
            answer[key] = any(key+" = "+repr(noun) in question for noun in ("batch", "batches"))
    return dict(id="r-3" if "rule" in answer else "r-2" if "applies_0" in answer else "r-1",teacher_identity=IDENTITY,
                answer=json.dumps(answer), structured=answer, finish_reason="stop", elapsed_ms=1.5,
                usage=dict(kind="provider_tokens",input=37,output=13,total=50))


def consumer(store):
    return submit_lesson(store, "line_subtotal","existing-quantity-port",
                         {"implementation":"def extend(x,y): return x*y"},
                         dict(id="arithmetic",teacher_identity=IDENTITY,finish_reason="stop"))


class InducedTransfers(unittest.TestCase):
    def setUp(self):
        base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.src=RamAdmissions(base/"donor")
        self.dst=RamAdmissions(base/"recipient")
        self.enterContext(patch.dict("os.environ",{"ANPM_AUTO_SLEEP":"off","ANPM_ROUTER_TEACHING":"off"}))
        self.enterContext(patch.object(teaching,"teacher_configuration",return_value=IDENTITY))
        consumer(self.src)
        consumer(self.dst)
        with patch.object(teaching,"request_teacher",side_effect=fake):
            self.result=teaching.discover(self.src,"specimen",LESSON)
        self.assertEqual(self.result["status"],"admitted")
        self.enterContext(patch.object(teaching,"request_teacher",side_effect=AssertionError("unexpected model call")))
        self.packet=transfer.export_evidence(self.src,"specimen")
        self.dstjob=self.dst.path/teaching.FOLDER/"jobs/specimen"

    def test_relocation_preserves_execution_source_witness_and_queries(self):
        # A compliant transport may reorder every JSON object's keys.
        packet=json.loads(json.dumps(self.packet,sort_keys=True))
        self.assertEqual(transfer.import_evidence(self.dst,packet),self.result)
        restarted=RamAdmissions(self.dst.path)
        self.assertEqual(transfer.export_evidence(restarted,"specimen"),self.packet)
        self.assertEqual(transfer.import_evidence(restarted,packet),self.result)
        rows=teaching.active_records(restarted)
        self.assertEqual(len(rows),1)
        self.assertEqual(evaluate(rows[0]["program"],30),63)
        info=json.loads((self.dstjob/"imported-evidence.json").read_text())
        self.assertEqual(info["destination_teacher_calls"],0)
        self.assertIn("self-asserted",info["teacher_identity_attestation"])

    def test_resigned_challenge_query_control_and_meter_fail_prior_to_publication(self):
        def bad_control(p):
            held=p["observations"]["challenges"]
            held["structured"]["applies_0"]=not held["structured"]["applies_0"]
            held["answer"]=json.dumps(held["structured"])
        def coherent_but_wrong(p):
            for name in ("demonstrations", "challenges"):
                record=p["observations"][name]
                for key in record["structured"]:
                    if key.startswith("value_"):
                        record["structured"][key]=2*int(key.split("_")[1])+4
                record["answer"]=json.dumps(record["structured"])
        edits=[
            lambda p:p.update(verifier="unknown"),
            lambda p:p.update(format="anpm.induced-evidence.v1"),
            lambda p:p["observations"]["request"].update(protocol="anpm.example-induction.v1"),
            lambda p:p["observations"].pop("source-audit"),
            lambda p:p["observations"]["source-audit"].update(id="r-1"),
            coherent_but_wrong,
            lambda p:p["proof"].update(source_id="a"*64),
            lambda p:p["proof"].update(graph_id="a"*64),
            lambda p:p["proof"].update(checks=dict(target=1,control=True)),
            lambda p:p["observations"]["challenges"].update(id="r-1"),
            lambda p:p["observations"]["challenges"]["teacher_identity"].update(api_key="credential"),
            lambda p:p["observations"]["challenges-query"]["messages"][1].update(content="Here is the answer"),
            lambda p:p["observations"]["challenges"]["usage"].update(output=False),
            lambda p:p["observations"]["challenges"].update(answer='{"port":"quantity","port":"quantity"}'),
            bad_control,
        ]
        for edit in edits:
            packet=deepcopy(self.packet)
            edit(packet)
            packet["sha256"]=transfer._digest({k:v for k,v in packet.items() if k!="sha256"})
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                transfer.import_evidence(self.dst,packet)
            self.assertFalse((self.dstjob/"import-pending.json").exists())
            self.assertFalse(teaching.active_records(self.dst))

    def test_empty_recipient_and_unsafe_id_and_oversize(self):
        other=RamAdmissions(self.dst.path.parent/"empty")
        with self.assertRaisesRegex(ValueError,"consumer"):
            transfer.import_evidence(other,self.packet)
        packet=deepcopy(self.packet)
        packet["observations"]["request"]["lesson_id"]="../escape"
        with self.assertRaisesRegex(ValueError,"ID"):
            transfer.import_evidence(self.dst,packet)
        packet=deepcopy(self.packet)
        packet["observations"]["demonstrations"]["answer"]="a"*transfer.MAX_PACKET_BYTES
        with self.assertRaisesRegex(ValueError,"checksum, version or size"):
            transfer.import_evidence(self.dst,packet)

    def test_crash_after_journaling_resumes_through_normal_discover_without_a_teacher_call(self):
        save=transfer._save
        def interrupt(path, data):
            if path.name=="demonstrations.json":
                raise OSError("simulated interruption")
            save(path,data)
        with patch.object(transfer,"_save",side_effect=interrupt), self.assertRaises(OSError):
            transfer.import_evidence(self.dst,self.packet)
        self.assertTrue((self.dstjob/"import-pending.json").exists())
        self.assertFalse(teaching.active_records(self.dst))
        with self.assertRaises(ValueError):
            teaching.discover(self.dst,"specimen","A different lesson entirely")
        self.assertEqual(teaching.discover(self.dst,"specimen",LESSON),self.result)
        self.assertFalse((self.dstjob/"import-pending.json").exists())
        self.assertEqual(transfer.export_evidence(self.dst,"specimen"),self.packet)

    def test_concurrent_retries_preserve_one_source_and_one_confirmation(self):
        with ThreadPoolExecutor(2) as executor:
            results=list(executor.map(lambda _:transfer.import_evidence(self.dst,self.packet),range(2)))
        self.assertEqual(results,[self.result]*2)
        _,directory=_where(self.dst,teaching.CLAIM,self.result["graph_id"])
        self.assertEqual(len(list(directory.glob("*.json"))),1)

    def test_conflicting_partial_job_and_damaged_installed_graph_do_not_overwrite(self):
        self.dstjob.mkdir(parents=True)
        conflict=self.dstjob/"request.json"
        conflict.write_text('{"lesson":"private existing observation"}')
        with self.assertRaisesRegex(ValueError,"different observations"):
            transfer.import_evidence(self.dst,self.packet)
        self.assertIn("private existing observation",conflict.read_text())
        _,proof_folder=_where(self.src,teaching.CLAIM,self.result["graph_id"])
        witness=proof_folder/(self.result["evidence_id"]+".json")
        witness.write_text("{}")
        with self.assertRaisesRegex(ValueError,"differs"):
            transfer.export_evidence(self.src,"specimen")
