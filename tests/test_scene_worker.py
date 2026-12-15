"""Replay archived scene observations through the production C++ worker.

The teacher callback supplies prior vote labels, not a live model evaluation.
Never open an operational store or modify archived checkpoints.
"""
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_native_grounded import grounded_library_path

LIB = Path(os.environ.get("ANPM_TEST_WORKERS_LIB", grounded_library_path().with_name("libanpm_workers.so")))
STUDIES = ROOT / "docs/experiments"
PAINT = STUDIES / "2026-12-13-ring-color-followup"
KEEP = STUDIES / "2026-12-13-preserved-scene-edits"
CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_void_p, C.POINTER(C.c_void_p))


@unittest.skipUnless(LIB.exists(), "build libanpm_workers")
class WorkerSceneTests(unittest.TestCase):
    def exercise(self, keep, tamper=False, wrong=False):
        source = KEEP / "teaching/clean-verified/store" if keep else PAINT / "teaching/prospective-rerun/pathways"
        case = next(x for x in (source / "router-teaching-v1/done").glob("*.json")
                    if json.loads(x.read_bytes())["kind"] == "scene")
        archived = json.loads(case.read_text())
        votes = [p["label"] for p in archived["probes"]]
        if wrong:
            votes[1] = votes[0]
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        db = Path(work.name) / "pathways"
        shutil.copytree(source, db, ignore=shutil.ignore_patterns("router-teaching-v1"))
        queue = db / "router-teaching-v1"
        (queue / "pending").mkdir(parents=True)
        if keep:
            shutil.copyfile(KEEP / "teaching/attempt-3/before-model.bin", queue / "model.bin")
        item = {k: v for k, v in archived.items()
                if k in ("kind", "variant", "prompt", "request_id", "teacher_id", "teacher_provider",
                         "teacher_adapter", "teacher_answer", "teacher_finish", "prompt_positions",
                         "decode_positions", "role_check", "reason", "parent_scene", "binding",
                         "child_revision", "parent_path", "child_path", "conversation_id", "id",
                         "created_at", "attempts", "candidate_ids", "teacher_module_sha256",
                         "teacher_png", "qualified", "teacher_graph_id", "teacher_program", "review_key")}
        if keep:
            item["parent_path"] = str(PAINT / "independent/after/0/parent")
            item["child_path"] = str(KEEP / "teaching/attempt-3/teacher-0")
        if tamper:
            item["child_revision"]["png_sha256"] = "0" * 64
        (queue / "pending" / case.name).write_text(json.dumps(item))
        lib = C.CDLL(str(LIB))
        libc = C.CDLL(None)
        libc.strdup.restype = C.c_void_p
        libc.strdup.argtypes = [C.c_char_p]
        lib.anpm_workers_free.argtypes = [C.c_void_p]
        lib.anpm_workers_last_error.restype = C.c_char_p
        lib.anpm_router_cycle_run_once.argtypes = [C.c_char_p, C.c_char_p, CB, C.c_void_p, C.POINTER(C.c_void_p)]
        questions = []

        @CB
        def teacher(query, labels, ctx, out):
            questions.append(query.decode())
            index = len(questions)-1
            if index >= len(votes):
                return 0
            completion = dict(id=f"test-{index}", route="inkling", answer=votes[index],
                              prompt_rows=12, decode_rows=2, finish_reason="eos")
            out[0] = libc.strdup(json.dumps(completion).encode())
            return 1

        arg = json.dumps(dict(force=True, skip_ram_check=True, enqueue_followups=False)).encode()
        raw = C.c_void_p()
        with patch.dict(os.environ, ANPM_ROUTER_TEACHING="manual", ANPM_TEACHER_ADAPTER="native"):
            rc = lib.anpm_router_cycle_run_once(bytes(db), arg, teacher, None, C.byref(raw))
            self.assertEqual(rc, 1, lib.anpm_workers_last_error())
            result = json.loads(C.string_at(raw))
            lib.anpm_workers_free(raw)
        self.assertTrue((queue / "done" / case.name).is_file(), (result, questions))
        actual = json.loads((queue / "done" / case.name).read_text())
        if tamper or wrong:
            self.assertEqual(actual["decision"], "withheld")
            self.assertEqual(actual["rules"], [])
            if tamper:
                self.assertFalse(questions)
        else:
            self.assertEqual(actual["decision"], "verified", (actual.get("reason"), questions))
            self.assertEqual(actual["rules"], archived["rules"])
            self.assertGreaterEqual(len(questions), 6)

    def test_qualified_named_material(self):
        self.exercise(False)

    def test_preservation_transfer(self):
        self.exercise(True)

    def test_wrong_object_vote(self):
        self.exercise(False, wrong=True)

    def test_inconsistent_revisions(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                self.exercise(keep, tamper=True)


if __name__ == "__main__":
    unittest.main()
