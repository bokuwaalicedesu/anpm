from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_client
import moc_router_cycle as cycle
from moc_part_quantity import PART_QUANTITY_CONTRACT
from moc_ram import RamAdmissions


QUESTION = ("A tart contains 1800 calories. Each slice contains 150 calories. "
            "Mara ate half of the tart. How many slices did Mara eat?")


class PartQuantityCycleTests(TestCase):
    def setUp(self):
        self.store = RamAdmissions(Path(self.enterContext(TemporaryDirectory()))/"pathways")
        self.enterContext(patch.dict(os.environ, {"ANPM_ROUTER_TEACHING":"manual","ANPM_AUTO_SLEEP":"off"}))

    def test_unknown_graph_returns_teacher_answer_and_enqueues_complete_evidence(self):
        teacher = {"id":"answer-1","route":"inkling","answer":"Mara ate 6 slices.",
                   "finish_reason":"eos","prompt_rows":37,"decode_rows":5,"teacher_adapter":"native"}
        with patch.object(moc_client, "native_control", return_value=teacher):
            run = moc_client.ask_moc(QUESTION, grounded=True, admissions_path=self.store, save=False)
        self.assertEqual(run["route"], "inkling")
        self.assertEqual(run["admission"]["decision"], "miss")
        self.assertEqual(run["admission"]["contract"], PART_QUANTITY_CONTRACT)
        key = run["router_feedback"]["work_id"]
        queued = cycle._read(self.store.path/cycle.FOLDER/"pending"/(key+".json"))
        self.assertEqual(queued["teacher_answer"], "Mara ate 6 slices.")
        self.assertEqual(queued["prompt"], QUESTION)
        self.assertIsNone(self.store.lookup_execution(PART_QUANTITY_CONTRACT))
        decision = cycle._teach({**queued, "store":str(self.store.path)},
                                lambda question, choices: "basic_math" if "basic_math" in choices else "")
        self.assertEqual(decision["qualification_kind"], "part_quantity")

    def test_review_migration_is_idempotent_and_excludes_unfinished_evidence(self):
        root = self.store.path/cycle.FOLDER
        base = dict(kind="request",execution_status="inkling",decision="withheld",prompt=QUESTION,
                    teacher_adapter="native",teacher_id="native-01",teacher_answer="6 slices.",
                    teacher_finish="eos",image_present=False,id="old-01",prompt_positions=37,decode_positions=5)
        cycle._save(root/"done"/"one.json", base)
        cycle._save(root/"done"/"two.json", {**base,"teacher_finish":"limit","id":"old-02"})
        with patch.dict(os.environ, {"ANPM_ROUTER_TEACHING":"off"}):
            self.assertEqual(cycle.revisit_quantity_reviews(self.store)["work_ids"], [])
        result=cycle.revisit_quantity_reviews(self.store)
        self.assertEqual(len(result["work_ids"]),1)
        self.assertEqual(result,cycle.revisit_quantity_reviews(self.store))
        self.assertEqual(len(list((root/"pending").glob("*.json"))),1)
        self.assertEqual(cycle._read(root/"done"/"one.json"),base)

    def test_strong_binding_can_test_a_scope_despite_a_different_domain_vote(self):
        from moc_router_text import teach
        source = ("A bale of wool weighs 900 grams. Each piece weighs 30 grams. "
                  "Kai used half the bale. How many pieces did Kai use?")
        item = dict(prompt=source, store=str(self.store.path), teacher_answer="Kai used 15 pieces.",
                    teacher_finish="eos")
        result = teach(item, lambda q, choices: "inventory_count")
        self.assertEqual(result["qualification_kind"], "part_quantity")
        self.assertEqual(result["proposed_domain"], "inventory_count")
        self.assertEqual(result["decision"], "proposed")
        self.assertEqual(list(self.store.path.glob("*.apm")), [])

    def test_scope_upgrade_reuses_primary_evidence_and_retains_failed_review(self):
        root = self.store.path/cycle.FOLDER
        source = ("A bale of wool weighs 900 grams. Each piece weighs 30 grams. "
                  "Kai used half the bale. How many pieces did Kai use?")
        base = dict(kind="request",execution_status="inkling",decision="withheld",prompt=source,
                    teacher_adapter="native",teacher_id="observed",teacher_answer="Kai used 15 pieces.",
                    teacher_finish="eos",id="scope-source",prompt_positions=22,decode_positions=6)
        cycle._save(root/"done"/"a.json", base)
        cycle._save(root/"done"/"b.json", {**base,"prompt":QUESTION,"id":"unscoped"})
        cycle._save(root/"done"/"c.json", {**base,"review_of":"another","id":"already-reviewed"})
        cycle._save(root/"done"/"d.json", {**base,"teacher_finish":"limit","id":"clipped"})
        result = cycle.revisit_scope_reviews(self.store)
        self.assertEqual(len(result["work_ids"]), 1)
        self.assertEqual(result, cycle.revisit_scope_reviews(self.store))
        pending = cycle._read(root/"pending"/(result["work_ids"][0]+".json"))
        self.assertEqual(pending["review_of"], base["id"])
        self.assertEqual(pending["teacher_id"], base["teacher_id"])
        self.assertEqual(cycle._read(root/"done"/"a.json"), base)

    def test_one_desktop_resume_completes_upgrade_after_prior_worker_releases_lease(self):
        import time
        root = self.store.path/cycle.FOLDER
        (root/"done").mkdir(parents=True)
        for version in (cycle.CONCEPT_REVIEW_VERSION,cycle.QUANTITY_REVIEW_VERSION):
            cycle._save(root/(version+".json"),{"work_ids":[]})
        stamp = root/(cycle.SCOPE_REVIEW_VERSION+".json")
        with patch.dict(os.environ, {"ANPM_ROUTER_TEACHING":"on"}):
            with cycle._lock(root/"service.lock"):
                self.assertTrue(cycle.resume(self.store))
                self.assertFalse(cycle.resume(self.store))
                self.assertFalse(stamp.exists())
            deadline = time.monotonic()+10
            while time.monotonic()<deadline and not stamp.exists():
                time.sleep(.025)
            self.assertEqual(cycle._read(stamp),{"work_ids":[]})
            self.assertFalse(cycle.resume(self.store))
