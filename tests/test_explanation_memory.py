from hashlib import sha256
from multiprocessing import get_context
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_explanation_memory as mem
from moc_auto_sleep import _sources
from moc_sleep_generation import source_identity


def lesson(name):
    topic = sha256(name.encode()).hexdigest()
    clauses = {
        1: f"{name} starts with a change in state.",
        2: f"{name} then produces a measurable signal.",
        3: f"In brief, {name} has a cause and an observed effect.",
        4: "A rarer material changes the signal’s size.",
    }
    original = (
        "  "
        + " ".join([clauses[1], clauses[2]])
        + "\n\n"
        + clauses[3]
        + "\n"
        + clauses[4]
        + "\n"
    )
    evidence = dict(
        topic=topic,
        teacher_answer=original,
        teacher_request_id="teacher-" + name,
        routing=dict(
            prompt="Explain " + name + " and the resulting signal.",
            groups=[
                dict(role="explanation", paragraph=1, nodes=[1, 2]),
                dict(role="summary", paragraph=2, nodes=[3]),
                dict(role="qualifier", paragraph=2, nodes=[4]),
            ],
        ),
    )
    return dict(
        clauses=clauses, edges=[(1, 2, 2), (2, 3, 3), (4, 2, 4)], evidence=evidence
    )


def write_lesson(path, name):
    mem.admit(path, **lesson(name))


class ExplanationMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {"ANPM_AUTO_SLEEP": "off"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_two_independent_topics_roundtrip_and_projection(self):
        first, second = lesson("alpha transfer"), lesson("beta rotation")
        one = mem.admit(self.root, **first)
        two = mem.admit(self.root, **second)
        self.assertNotEqual(one["topic"], two["topic"])
        before = mem.measure(self.root)
        for k, expected in (
            ("source_count", 2),
            ("topic_count", 2),
            ("edge_count", 6),
            ("node_count", 8),
        ):
            self.assertEqual(before[k], expected)
        self.assertEqual(
            before["resident_packed_bytes"],
            before["packed_graph_bytes"]
            + before["routing_descriptor_bytes"]
            + before["topic_directory_bytes"],
        )
        self.assertEqual(
            before["committed_ssd_file_bytes"], before["actual_ssd_file_bytes"]
        )
        self.assertGreaterEqual(
            before["allocated_ssd_file_bytes"], before["actual_ssd_file_bytes"]
        )
        with patch.object(
            mem, "_unpack", side_effect=AssertionError("catalog expanded prose")
        ):
            self.assertEqual(
                {r["topic"] for r in mem.catalog(self.root)},
                {one["topic"], two["topic"]},
            )
        with patch.object(mem, "_unpack", wraps=mem._unpack) as expand:
            summary = mem.explain(self.root, [3], topic=one["topic"], groups=[[3]])
            self.assertEqual(expand.call_count, 1)
        self.assertEqual(summary["answer"], first["clauses"][3])
        self.assertEqual(summary["node_ids"], [3])
        self.assertEqual(summary["edges"], [[2, 3, 3]])
        full = mem.explain(
            self.root, [1, 2, 3, 4], topic=two["topic"], groups=[[1, 2], [3, 4]]
        )
        self.assertEqual(full["node_ids"], [1, 2, 3, 4])
        self.assertEqual(len(full["groups"]), 2)
        self.assertIn("beta rotation", full["answer"])
        self.assertNotIn("alpha transfer", full["answer"])
        self.assertIsNone(mem.explain(self.root, [99], topic=one["topic"]))
        self.assertIsNone(mem.explain(self.root, [1], topic="f" * 64))
        mem._CACHE.clear()
        self.assertEqual(
            mem.read_teacher_answer(self.root, one["answer_sha256"]).encode(),
            first["evidence"]["teacher_answer"].encode(),
        )
        self.assertEqual(
            mem.explain(self.root, [2], topic=two["topic"])["node_ids"], [1, 2]
        )

    def test_preserves_distinct_bullets_in_a_single_paragraph(self):
        data = lesson("two materials")
        data["clauses"][1] = "- **First:** This material conducts heat."
        data["clauses"][2] = "- **Second:** The other material insulates."
        admission = mem.admit(self.root, **data)
        answer = mem.explain(self.root, [1, 2], groups=[[1, 2]], topic=admission["topic"])
        self.assertEqual(answer["answer"], data["clauses"][1] + "\n" + data["clauses"][2])

    def test_interrupted_commit_then_retry(self):
        first = mem.admit(self.root, **lesson("incumbent"))
        next_lesson = lesson("novel")
        new_source = sha256(
            next_lesson["evidence"]["teacher_answer"].encode()
        ).hexdigest()
        old_replace = os.replace

        def interrupt(a, b):
            if Path(b).name == "state.bin":
                raise OSError("simulated failed publication")
            return old_replace(a, b)

        with (
            patch.object(mem.os, "replace", side_effect=interrupt),
            self.assertRaises(OSError),
        ):
            mem.admit(self.root, **next_lesson)
        self.assertIsNone(
            mem.explain(self.root, [1], topic=next_lesson["evidence"]["topic"])
        )
        self.assertIsNotNone(mem.explain(self.root, [1], topic=first["topic"]))
        with self.assertRaises(KeyError):
            mem.read_teacher_answer(self.root, new_source)
        m = mem.measure(self.root)
        self.assertGreater(m["actual_ssd_file_bytes"], m["committed_ssd_file_bytes"])
        mem.admit(self.root, **next_lesson)
        self.assertEqual(mem.measure(self.root)["source_count"], 2)
        self.assertFalse(mem.admit(self.root, **next_lesson)["changed"])

    def test_conflicting_decompositions_cannot_merge_local_ids(self):
        first = lesson("shared title")
        a = mem.admit(self.root, **first)
        alternate = lesson("different semantics")
        alternate["evidence"]["topic"] = a["topic"]
        b = mem.admit(self.root, **alternate)
        self.assertTrue(b["retained_prior_decomposition"])
        self.assertFalse(b["graph_changed"])
        self.assertEqual(
            mem.explain(self.root, [1], topic=a["topic"])["answer"], first["clauses"][1]
        )
        self.assertEqual(
            mem.read_teacher_answer(self.root, b["answer_sha256"]),
            alternate["evidence"]["teacher_answer"],
        )

    def test_cycles_dangling_wires_and_checksum_fail_closed(self):
        data = lesson("test")
        for edges in ([(1, 2, 1), (2, 1, 2)], [(1, 17, 3)]):
            with self.assertRaises(ValueError):
                mem.admit(self.root, data["clauses"], edges, evidence=data["evidence"])
        result = mem.admit(self.root, **data)
        path = self.root / mem.DIRECTORY / "state.bin"
        body = path.read_bytes()
        replacement = path.with_suffix(".broken")
        replacement.write_bytes(body[:-1] + bytes([body[-1] ^ 255]))
        # The production checkpoint contract is an atomic swap. This exercises
        # live-reader invalidation even on filesystems with coarse mtimes.
        os.replace(replacement, path)
        self.assertIsNone(mem.explain(self.root, [1], topic=result["topic"]))
        mem._CACHE.clear()  # A cold process must independently reject the checksum.
        self.assertIsNone(mem.explain(self.root, [1], topic=result["topic"]))
        with self.assertRaises(ValueError):
            mem.admit(self.root, **lesson("later"))

    def test_concurrent_distinct_admissions_and_sleep_reconciliation(self):
        start = source_identity(self.root)
        ctx = get_context("fork")
        workers = [
            ctx.Process(target=write_lesson, args=(self.root, "topic-" + str(i)))
            for i in (1, 2, 1, 2, 3)
        ]
        for proc in workers:
            proc.start()
        for proc in workers:
            proc.join(15)
            self.assertEqual(proc.exitcode, 0)
        self.assertEqual(mem.measure(self.root)["topic_count"], 3)
        self.assertEqual(mem.measure(self.root)["source_count"], 3)
        self.assertEqual(source_identity(self.root), start)
        self.assertIn(mem.DIRECTORY + "/state.bin", _sources(self.root))


if __name__ == "__main__":
    unittest.main()
