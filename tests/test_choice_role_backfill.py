"""A previous wording miss becomes teachable only after its arithmetic is available."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_router_cycle as cycle
from moc_admission import ram_admission_store
from moc_repeated_choices import CONTRACT, graph, qualify


MISS = "How many riffs? There are three measures. Pick one of four tones in each, allowing repeats."
SEED = ("A code has 5 positions and 4 letters. Letters may repeat. All positions must be filled. "
        "How many codes are possible?")


def request(prompt, answer, teacher_id):
    return dict(kind="request", prompt=prompt, teacher_answer=answer, teacher_id=teacher_id,
                execution_status="teacher", teacher_finish="eos", teacher_adapter="native")


class ChoiceRoleBackfill(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.root = cycle._journal(self.store)
        env = patch.dict(os.environ, {"ANPM_ROUTER_TEACHING":"manual", "ANPM_ROUTER_BATCH_SIZE":"8"})
        env.start()
        self.addCleanup(env.stop)
        self.stamp = self.root / (cycle.CHOICE_ROLE_READY_VERSION + ".json")

    def test_miss_and_new_arithmetic_in_same_batch_requeue_after_both_receipts(self):
        self.assertEqual(cycle.revisit_choice_role_reviews(self.store), {"work_ids":[]})
        self.assertFalse(self.stamp.exists())
        first = cycle._enqueue(self.store, request(MISS, "64", "miss"), kick=False)["id"]
        cycle._enqueue(self.store, request(SEED, "The answer is 1024.", "seed"), kick=False)
        seen = []
        def review(item, nominate):
            seen.append(item["prompt"])
            if item["prompt"] == MISS:
                self.assertIsNone(ram_admission_store(self.store).lookup_execution(CONTRACT))
                return dict(decision="withheld", rules=[], reason="Counting graph unavailable.")
            return qualify(item, ram_admission_store(self.store), "basic_math")
        witnesses = [dict(id=str(i), answer=f"RESULT = {total}", teacher_adapter="native",
                          teacher_provider="Inkling 2 Mini", prompt_rows=20, decode_rows=9,
                          finish_reason="eos") for i,total in enumerate((9,16,64),1)]
        with patch("moc_scalar_relation.worked_probe", side_effect=witnesses):
            processed = cycle.drain(self.store, verifier=review, check=lambda: None)
        self.assertEqual(processed["completed"], 2, processed)
        self.assertEqual(seen, [MISS, SEED])
        backfill, = cycle._read(self.stamp)["work_ids"]
        row = cycle.status(self.store, backfill)
        self.assertEqual((row["state"], row["prompt"]), ("pending", MISS))
        source = cycle._read(self.root / "pending" / (backfill + ".json"))
        self.assertEqual((source["review_of"], source["teacher_id"]), (first, "miss"))
        self.assertEqual(cycle.revisit_choice_role_reviews(self.store)["work_ids"], [backfill])

    def test_upgrade_from_empty_legacy_marker_reuses_work_identity(self):
        done = self.root / "done"
        done.mkdir(parents=True)
        item = {**request(MISS, "64", "earlier"), "id":"prior", "decision":"withheld"}
        cycle._save(done / "prior.json", item)
        for version in (*cycle.ARCHIVE_REVIEW_VERSIONS,cycle.CHOICE_ROLE_REVIEW_VERSION):
            cycle._save(self.root / (version + ".json"), {"work_ids":[]})
        self.assertFalse(cycle._needs_upgrade(self.root))
        g = graph()
        evidence = dict(teacher_equation="choices ** slots", teacher_answer_sha256="0"*64,
                        teacher_request_id="arithmetic", proof="independent numerical checks")
        ram_admission_store(self.store).admit(CONTRACT,[n["op"] for n in g["nodes"]],evidence,graph=g)
        self.assertTrue(cycle._needs_upgrade(self.root))
        backfill, = cycle.revisit_choice_role_reviews(self.store)["work_ids"]
        pending = self.root / "pending" / (backfill + ".json")
        self.assertEqual(cycle._read(pending)["review_key"], cycle.CHOICE_ROLE_REVIEW_VERSION + "/prior")
        self.assertFalse(cycle._needs_upgrade(self.root))
        # Simulate an interruption after queue publication but before the scan marker.
        self.stamp.unlink()
        self.assertEqual(cycle.revisit_choice_role_reviews(self.store)["work_ids"], [backfill])
        self.assertEqual(list(pending.parent.glob("*.json")), [pending])

