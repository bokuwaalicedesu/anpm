"""Regression checks for retiring resident copies and ordering a stable offline scan."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_context_links import contract_id, remember
from moc_ram import Packed, RamAdmissions, encode
from moc_sleep_priority import plan_scan, trace_uses

study_dir=ROOT/"docs/experiments/2026-12-12-direct-consolidation"
spec=importlib.util.spec_from_file_location("sleep_capture_for_tests",study_dir/"capture.py")
capture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class ReferenceRetirementTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"store"
        self.store=RamAdmissions(self.path,sync_policy="always",root_policies={"pending":"manual"})
        self.contract={"domain":"kept","operation":"witness"}
        self.key=bytes.fromhex(contract_id(self.contract))
        self.file=self.path/(self.key.hex()+".apm")
        self.store.admit(self.contract,["recorded"],{"teacher":"immutable receipt"})

    def test_retire_clean_once_and_rehydrate_executable_and_full_evidence(self):
        saved=self.file.read_bytes()
        initial=self.store.lookup_id(self.key.hex(),include_evidence=True)
        retained=self.store._retained
        self.assertGreater(retained,0)
        self.assertEqual(self.store.release_checkpointed([bytes(32),self.key,self.key]),1)
        self.assertEqual(self.store._retained,0)
        self.assertEqual(self.file.read_bytes(),saved)
        self.assertEqual(self.store.lookup_id(self.key.hex(),include_evidence=True),initial)
        self.assertEqual(self.store._retained,retained)
        reopened=RamAdmissions(self.path)
        self.assertEqual(reopened.lookup_id(self.key.hex(),include_evidence=True),initial)

    def test_dirty_record_survives_until_checkpointed(self):
        other={"domain":"pending","operation":"new"}
        key=bytes.fromhex(contract_id(other))
        self.store.admit(other,["later"],{"source":"unflushed"})
        self.assertEqual(self.store.release_checkpointed([self.key,key]),1)
        self.assertEqual(self.store.metadata_residency(other),"pending")
        self.assertEqual(self.store.lookup_execution(other)["program"],["later"])
        self.assertFalse((self.path/(key.hex()+".apm")).exists())
        self.store.flush()
        self.assertEqual(self.store.release_checkpointed([key]),1)

    def test_damaged_absent_and_disagreeing_checkpoints_keep_the_only_resident_copy(self):
        good=self.file.read_bytes()
        packed=Packed.read(self.file,self.key)
        replacement=packed._replace(program=encode(["different"])).serialize()
        for damaged in (None,good[:-1]+bytes([good[-1]^1]),replacement):
            with self.subTest(missing=damaged is None):
                if damaged is None:
                    self.file.unlink()
                else:
                    self.file.write_bytes(damaged)
                retained=self.store._retained
                self.assertEqual(self.store.release_checkpointed([self.key]),0)
                self.assertIn(self.file.name,self.store.checkpoint_errors)
                self.assertEqual(self.store.lookup_execution(self.contract)["program"],["recorded"])
                self.assertEqual(self.store._retained,retained)
        self.file.write_bytes(good)
        self.assertEqual(self.store.release_checkpointed([self.key]),1)
        self.assertNotIn(self.file.name,self.store.checkpoint_errors)


class PriorityAndCaptureTests(unittest.TestCase):
    def test_recent_hot_older_fairness_and_malformed_receipts(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            items=[dict(domain="example",operation=str(i)) for i in range(9)]
            rows=[SimpleNamespace(key=bytes.fromhex(contract_id(c)),changed=i,contract=c) for i,c in enumerate(items)]
            link=remember(root,items[2],"read",items[4],"a","b")
            logs=root/"requests"
            logs.mkdir()
            edge={"from":link.parent+"/2","to":link.target+"/0","role":link.role}
            def trace(name,used,edges,order):
                stage={"name":"plan","details":{"dendrite":{"used":used,"role":"read"},"edges":edges}}
                file=logs/(name+".json")
                file.write_text(json.dumps({"trace":{"stages":[stage,stage]}}))
                os.utime(file,ns=(1_700_000_000_000_000_000+order,)*2)
            trace("original",True,[edge,edge],1)
            trace("repeat",True,[edge],2)
            trace("unused",False,[edge],3)
            trace("string false","false",[edge],4)
            trace("bad node",True,[dict(edge,to="not a node")],5)
            heat=trace_uses(root)
            self.assertEqual((heat["receipts_examined"],heat["unreadable"]),(5,2))
            self.assertEqual(heat["edges"],[{"sender":link.parent,"receiver":link.target,"role":"read","requests":2}])
            self.assertEqual(trace_uses(root,limit=1)["edges"],[])
            self.assertRaises(ValueError,trace_uses,root,limit=-1)
            heat["edges"].append(dict(sender=rows[3].key.hex(),receiver=rows[5].key.hex(),role="made up",requests=999))
            result=plan_scan(rows,root,heat)["roots"]
            self.assertEqual([(r["operation"],r["priority"]) for r in result[:4]],
                             [("8","recent"),("4","dendrite use"),("7","recent"),("0","older")])
            self.assertEqual([r["operation"] for r in result[1:2]],["4"])
            self.assertEqual({r["operation"] for r in result if r["observed_link_requests"]},{"2","4"})
            self.assertEqual(len({r["contract"] for r in result}),len(rows))
            with self.assertRaisesRegex(ValueError,"Duplicate"):
                plan_scan(rows+[rows[0]],root,heat)

    def test_mutation_aborts_and_retry_uses_exact_portable_bytes(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);source=root/"source";source.mkdir()
            rec=source/"record.apm";rec.write_bytes(b"version0")
            private=source/"requests";private.mkdir();(private/"one.json").write_text("private")
            out,archive,manifest=(root/name for name in ("snapshot","portable.tar.gz","manifest.json"))
            original_copy=capture.shutil.copy2
            def racing_copy(src,dst):
                result=original_copy(src,dst)
                if Path(src)==rec:
                    before=rec.stat()
                    rec.write_bytes(b"version1")
                    os.utime(rec,ns=(before.st_atime_ns,before.st_mtime_ns))
                return result
            with patch.object(capture.shutil,"copy2",side_effect=racing_copy):
                with self.assertRaisesRegex(RuntimeError,"changed"):
                    capture.capture(source,out,archive,manifest)
            self.assertFalse(any(f.exists() for f in (out,archive,manifest)))
            capture.capture(source,out,archive,manifest)
            self.assertEqual((out/"requests/one.json").read_text(),"private")
            record=json.loads(manifest.read_text())
            self.assertEqual(record["portable_sha256"],sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(set(record["portable_records"]),{"record.apm"})
            with tarfile.open(archive) as tar:
                self.assertEqual(tar.getnames(),["record.apm"])
                self.assertEqual(tar.extractfile("record.apm").read(),rec.read_bytes())

    def test_capture_refuses_target_aliases_and_preserves_existing_evidence(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);source=root/"source";source.mkdir()
            out,archive,manifest=(root/name for name in ("snapshot","output.tar.gz","manifest.json"))
            for dst,a,m in ((out,out,manifest),(out,archive,archive),(out,out/"archive.tgz",manifest),
                            (out,source/"output.tgz",manifest)):
                with self.assertRaises(ValueError):
                    capture.capture(source,dst,a,m)
            archive.write_bytes(b"prior evidence")
            with self.assertRaises(ValueError):
                capture.capture(source,out,archive,manifest)
            self.assertEqual(archive.read_bytes(),b"prior evidence")
            self.assertFalse(out.exists())
            self.assertFalse(manifest.exists())
