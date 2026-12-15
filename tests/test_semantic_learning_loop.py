"""Evidence from a real native teacher, served in an empty, network-isolated store."""
import ctypes as ct
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "docs/experiments/2026-12-15-v2/verification/replay"
BUILD = Path(os.environ.get("ANPM_BUILD_DIR", Path.home() / ".cache/anpm/20a8e6a8079f/build-Release"))
SOURCE = next((FIXTURE / "pending").glob("ed7ad*.json"))
PROMPT = json.loads(SOURCE.read_text())["prompt"]


@unittest.skipUnless(os.environ.get("ANPM_TEST_LESSON_REPLAY") == "1",
                     "Run inside an isolated network namespace with the pinned observer endpoint")
class NativeLessonReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # No teacher process can be reached. CLI requests must use the hash-checked fixture.
        if any(p.name != "lo" for p in Path("/sys/class/net").iterdir()):
            # Some WSL kernels expose original interfaces in sysfs after unshare.
            routes = Path("/proc/net/route").read_text().splitlines()[1:]
            if routes:
                raise RuntimeError("Require unshare -Urn")
        cls.engine = ct.CDLL(str(BUILD / "libanpm_engine.so"))
        cls.engine.anpm_engine_ask.argtypes = [ct.c_char_p]*3+[ct.c_void_p]*4+[ct.POINTER(ct.c_void_p)]
        cls.engine.anpm_engine_free.argtypes = [ct.c_void_p]
        cls.engine.anpm_engine_last_error.restype = ct.c_char_p

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "isolated"
        pending = self.store / "router-teaching-v1/pending"
        pending.mkdir(parents=True)
        shutil.copy(SOURCE, pending)
        # Each study has its own teacher receipts, including several with the
        # same purpose but different inputs. Keep the two lessons independent.
        self.copy_proofs(PROMPT)

    def copy_proofs(self, prompt):
        folder = next(f.parent for f in (FIXTURE/"proofs").glob("*/*.json")
                      if prompt in str(json.loads(f.read_text())["request"]))
        shutil.copytree(folder, self.store/"learning-v2/proofs"/folder.name)

    def review(self, arg="--review-pending", mode="manual"):
        env = {**os.environ, "ANPM_TEACHER_ADAPTER":"native", "ANPM_ROUTER_TEACHING":mode,
               "ANPM_AUTO_SLEEP":"off", "ANPM_SEMANTIC_TEACHING":"on"}
        return json.loads(subprocess.check_output([BUILD/"anpm-learn", "--store", self.store, arg],
                                                env=env, timeout=120))

    def ask(self, prompt, **opts):
        opts.update(offline=True, read_only=True)
        out = ct.c_void_p()
        rc = self.engine.anpm_engine_ask(os.fsencode(self.store), prompt.encode(), json.dumps(opts).encode(),
                                         None, None, None, None, ct.byref(out))
        self.assertEqual(rc, 1, self.engine.anpm_engine_last_error())
        try:
            row = json.loads(ct.string_at(out))
        finally:
            self.engine.anpm_engine_free(out)
        self.assertEqual(row["foreground_teacher_calls"], [])
        return row

    def test_native_replay_and_new_values(self):
        self.assertEqual(self.review(mode="off")["decision"], "disabled")
        self.assertFalse(list(self.store.glob("*.apm")))
        self.assertIsNone(self.ask(PROMPT)["answer"])
        report = self.review()
        self.assertEqual(report["decision"], "processed", report)
        event = report["events"][0]
        self.assertEqual(event["calls"], 0)
        self.assertEqual(event["decision"], "published", event)
        self.assertEqual(len(list(self.store.glob("*.apm"))), 2)
        self.assertEqual(self.review()["decision"], "idle")
        snap = self.review("--status")
        self.assertEqual(snap["last_update"]["model_id"], snap["model_id"])
        self.assertGreaterEqual(snap["examples"], 2)
        self.assertEqual(self.ask(PROMPT)["answer"], "18 miles")
        fresh = PROMPT.replace("5 mph", "9 mph").replace("4 mph", "6 mph").replace("2 hours","3 hours")
        self.assertEqual(self.ask(fresh)["answer"], "45 miles")
        for opts in (dict(semantic_disable_links=True), dict(semantic_work_limit=1), dict(semantic_mode="off")):
            self.assertIsNone(self.ask(fresh, **opts)["answer"])
        for changed in (fresh.replace("9 mph","9 kph"), fresh.replace("6 mph","-6 mph"),
                        fresh.replace("3 hours","3 minutes"), fresh.replace("opposite directions","the same direction"),
                        fresh.replace("9 mph","90000 mph"), fresh.replace("3 hours","3.5 hours")):
            self.assertIsNone(self.ask(changed)["answer"], changed)
        question = self.ask(fresh.replace("After 3 hours, ", ""), conversation={})
        self.assertEqual(question["semantic"]["decision"], "clarify")
        self.assertEqual(self.ask("3 hours",conversation=question["conversation_state"])["answer"],"45 miles")
        self.assertIsNone(self.ask("3 hours", conversation={})["answer"])

    def test_paired_interventions(self):
        pending = self.store/"router-teaching-v1/pending"
        (pending/SOURCE.name).unlink()
        job = next((FIXTURE/"pending").glob("41477*.json"))
        shutil.copy(job, pending)
        source = json.loads(job.read_text())["prompt"]
        self.copy_proofs(source)
        event = self.review()["events"][0]
        self.assertEqual(event["decision"], "published", event)
        self.assertEqual(event["calls"], 0)
        self.assertEqual(len(event["proofs"]), 11)
        self.assertEqual(self.ask(source)["answer"], "18 miles")
        new = source.replace("6 mph", "9 mph").replace("3 mph","5 mph").replace("2 hours","4 hours")
        swap = new.replace("east","tmp").replace("west","east").replace("tmp","west")
        for p in (new,swap):
            self.assertEqual(self.ask(p)["answer"], "56 miles")
        for p in (new.replace("west","east"), new.replace("east","west"),
                  new.replace("east","north"), new.replace("west at","at"),
                  new.replace("5 mph.", "5 mph but stops early."),
                  new.replace("the same point", "different points"),
                  new.replace("What distance separates the runners", "How far did Kim travel")):
            self.assertIsNone(self.ask(p)["answer"], p)

    @unittest.skipUnless(os.environ.get("ANPM_TEST_LESSON_BASE"), "Requires the study's 170-record starting snapshot")
    def test_preserve_unresolved_language_across_domains(self):
        # Replay in acquisition order. Never open the actual source checkpoint for writing.
        base = Path(os.environ["ANPM_TEST_LESSON_BASE"]).resolve()
        roots = list(base.glob("*.apm"))
        self.assertEqual(len(roots), 170)
        for path in roots:
            shutil.copyfile(path, self.store/path.name)
        shutil.copytree(base/"context-links", self.store/"context-links")
        shutil.copytree(FIXTURE/"proofs", self.store/"learning-v2/proofs", dirs_exist_ok=True)
        pending = self.store/"router-teaching-v1/pending"
        files = sorted((FIXTURE/"pending").glob("*.json"),
                       key=lambda path: json.loads(path.read_text())["created_at"])
        self.assertEqual(len(files), 14)
        reports = []
        for group in (files[:6], files[6:]):
            for path in group:
                created = json.loads(path.read_text())["created_at"]
                shutil.copyfile(path, pending/path.name)
                os.utime(pending/path.name, (created,created))
            reviewed = self.review()
            self.assertEqual(reviewed["decision"], "processed", reviewed.get("reason"))
            reports.extend(reviewed["events"])
        self.assertEqual(len(reports), 14)
        self.assertEqual(sum(e["calls"] for e in reports), 0)
        self.assertEqual(sum(e["decision"] == "published" for e in reports), 8)
        self.assertEqual(self.review()["decision"], "idle")
        self.assertEqual(len(list(self.store.glob("*.apm"))), 175)
        self.assertEqual(len(list((self.store/"context-links").glob("*.acl"))), 73)
        # The first candidate accidentally treated official results as crossing order.
        # Rehearsing the ambiguous earlier request must veto that candidate.
        fit = json.loads(next((self.store/"learning-v2/fits").glob("6e94*.json")).read_text())
        self.assertTrue(fit["rejected_candidate"]["serving"]["unverified_answer"])
        self.assertEqual(fit["training_runs"], 2)
        self.assertGreater(fit["frozen_features"], 0)
        self.assertTrue(fit["serving"]["pass"])
        prompts = {f.name[:4]: json.loads(f.read_text())["prompt"] for f in files}
        self.assertIsNone(self.ask(prompts["ef93"])["answer"])
        self.assertEqual(self.ask(prompts["6e94"])["answer"], "8 miles")
        self.assertEqual(self.ask(prompts["4147"])["answer"], "18 miles")

    def test_invalid_proof_does_not_publish(self):
        entry = next((self.store/"learning-v2/proofs").glob("*/*.json"))
        receipt = json.loads(entry.read_text())
        receipt["receipt"]["answer"] = "unproved"
        entry.write_text(json.dumps(receipt))
        result = self.review()
        self.assertEqual(result["events"][0]["decision"],"withheld")
        self.assertFalse(list(self.store.glob("*.apm")))
        self.assertFalse((self.store/"semantic-model.v2/active.lsm").exists())

    def test_defer_mismatched_adapter(self):
        f = self.store/"router-teaching-v1/pending"/SOURCE.name
        data = json.loads(f.read_text())
        data["teacher_adapter"] = "http"
        f.write_text(json.dumps(data))
        self.assertEqual(self.review()["decision"],"idle")
        self.assertFalse(list(self.store.glob("*.apm")))

if __name__ == "__main__":
    unittest.main()

