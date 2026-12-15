"""Public enrollment, cold installer and self-contained evidence regressions."""
import json
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from moc_portable_bundle import CATALOG, ROOT, _allowed, _entry, export_store, import_store
from moc_portable_capabilities import registry
from moc_ram import RamAdmissions
from moc_teaching_loop import record_trial


class PortableBundleTests(unittest.TestCase):
    def setUp(self):
        from moc_portable_teaching import submit_lesson
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.area=Path(tmp.name)
        self.store=RamAdmissions(self.area/"original")
        self.bundle=self.area/"lessons.zip"
        self.target=self.area/"relocated"
        self.enterContext(patch.dict(os.environ,ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off"))
        self.identity={"model":"test teacher","adapter":"submitted"}
        self.proposal={"implementation":"def extend(unit_price_cents, quantity):\n    return unit_price_cents * quantity"}
        self.receipt=dict(id="observed-1",teacher_identity=self.identity,finish_reason="stop",
                          answer=json.dumps(self.proposal),usage={"prompt_tokens":9,"completion_tokens":11},elapsed_ms=5)
        self.result=submit_lesson(self.store,"line_subtotal","arithmetic-1",self.proposal,self.receipt)
        self.assertEqual(self.result["status"],"admitted")

    def amend(self, name, transform, *, capture_hash=True):
        with ZipFile(self.bundle) as z:
            contents={n:z.read(n) for n in z.namelist()}
        payload=transform(contents.get(name))
        contents[name]=payload
        if capture_hash:
            manifest=json.loads(contents["manifest.json"])
            manifest["files"][name]={"sha256":sha256(payload).hexdigest(),"bytes":len(payload)}
            contents["manifest.json"]=json.dumps(manifest).encode()
        with ZipFile(self.bundle,"w") as out:
            for n,data in contents.items():
                _entry(out,n,data)

    def test_exact_source_scoping_reopen_and_idempotent_recovery(self):
        from moc_portable_teaching import verify_installed
        (self.store.path/"unrelated-private-file.txt").write_text("privacy fixture")
        cap=registry()["line_subtotal"]
        other=record_trial(self.store,domain=cap.claim_domain,relation=cap.graph_id,source_id="unpublished",
                           teacher_id="unused",checks=dict(target=True,control=True),evidence={})
        result=export_store(self.store,self.bundle)
        self.assertEqual(result["lessons"],["arithmetic-1"])
        repeated=export_store(self.store,self.area/"repeat.zip")
        self.assertEqual(result["sha256"],repeated["sha256"])
        with ZipFile(self.bundle) as z:
            self.assertFalse(any(other["evidence_id"] in n or "private" in n for n in z.namelist()))
        with patch("moc_connected_teacher.request_teacher",side_effect=AssertionError("teacher unavailable")):
            self.target.mkdir()  # A new empty destination is also supported.
            receipt=import_store(self.bundle,self.target)
            self.assertEqual(receipt["sha256"],result["sha256"])
            self.assertIs(verify_installed(RamAdmissions(self.target),"arithmetic-1"),True)
            self.assertEqual(import_store(self.bundle,self.target)["status"],"already_installed")

    def test_second_id_for_identical_signed_program_exports_each_witness(self):
        from moc_portable_teaching import submit_lesson, verify_installed
        same=submit_lesson(self.store,"line_subtotal","arithmetic-2",self.proposal,{**self.receipt,"id":"observed-2"})
        self.assertEqual(same["status"],"admitted")
        result=export_store(self.store,self.bundle)
        self.assertEqual(len(result["lessons"]),2)
        import_store(self.bundle,self.target)
        self.assertTrue(all(verify_installed(RamAdmissions(self.target),id) for id in result["lessons"]))

    def test_foreign_files_in_progress_and_noncanonical_paths(self):
        marker=self.store.path/ROOT/"installing.json"
        marker.write_text("{}")
        with self.assertRaisesRegex(ValueError,"in progress"):
            export_store(self.store,self.bundle)
        self.assertFalse(self.bundle.exists())
        marker.unlink()
        export_store(self.store,self.bundle)
        for name in ("../outside","/absolute","portable-teaching-v1/jobs/bad/key.pem",
                     "portable-teaching-v1/jobs/../observation.json","teaching-v1\\claims\\file"):
            self.assertFalse(_allowed(name),name)
        self.amend("portable-teaching-v1/jobs/ghost/request.json",lambda _:b"{}")
        with self.assertRaisesRegex(ValueError,"unclaimed"):
            import_store(self.bundle,self.target)
        self.assertFalse(self.target.exists())

    def test_self_consistent_manifest_cannot_validate_incorrect_arithmetic(self):
        export_store(self.store,self.bundle)
        observation=f"{ROOT}/jobs/arithmetic-1/observation.json"
        def replace(content):
            parsed=json.loads(content)
            parsed["proposal"]["implementation"]="def extend(a, b):\n    return a + b"
            return json.dumps(parsed).encode()
        self.amend(observation,replace)
        with self.assertRaises(ValueError):
            import_store(self.bundle,self.target)
        self.assertFalse(self.target.exists())

    def test_corruption_occupied_destination_and_outside_symlink_preserve_old_state(self):
        export_store(self.store,self.bundle)
        self.target.mkdir()
        kept=self.target/"existing"
        kept.write_bytes(b"existing unrelated project")
        with self.assertRaisesRegex(ValueError,"fresh destination"):
            import_store(self.bundle,self.target)
        self.assertEqual(kept.read_bytes(),b"existing unrelated project")
        linked=self.area/"link"
        linked.symlink_to(self.target,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,"canonical"):
            import_store(self.bundle,linked)
        self.amend(CATALOG,lambda _:b"{}",capture_hash=False)
        with self.assertRaisesRegex(ValueError,"checksum"):
            import_store(self.bundle,self.area/"new")
        self.assertFalse((self.area/"new").exists())

    def test_unknown_verifier_version_is_rejected_before_install(self):
        export_store(self.store,self.bundle)
        def different(data):
            obj=json.loads(data)
            obj["capabilities"]["line_subtotal"]="future-verifier"
            return json.dumps(obj).encode()
        self.amend("manifest.json",different,capture_hash=False)
        with self.assertRaisesRegex(ValueError,"different version"):
            import_store(self.bundle,self.target)
        self.assertFalse(self.target.exists())

    def test_rehashed_witness_corruption_cannot_gain_authority(self):
        export_store(self.store,self.bundle)
        with ZipFile(self.bundle) as z:
            witness,=[n for n in z.namelist() if n.startswith("teaching-v1/") and n.endswith(".json")]
        def change(data):
            obj=json.loads(data)
            obj["teacher_id"]="different request"
            return json.dumps(obj).encode()
        self.amend(witness,change)
        with self.assertRaisesRegex(ValueError,"source and observation"):
            import_store(self.bundle,self.target)
        self.assertFalse(self.target.exists())

    def test_lesson_with_transport_secrets_fails_export(self):
        obs=self.store.path/ROOT/"jobs/arithmetic-1/observation.json"
        record=json.loads(obs.read_bytes())
        record["receipt"]["authorization"]="example redacted test header"
        obs.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,"credentials"):
            export_store(self.store,self.bundle)
        self.assertFalse(self.bundle.exists())
