from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_sleep_cycle as cycle
from moc_ram import RamAdmissions
from moc_sleep_generation import START, StaleGeneration, head, source_identity


class AutomaticCycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "store"
        self.path.mkdir()
        self.reports = Path(self.temp.name) / "evidence"

    def seed(self):
        with tarfile.open(cycle.REFERENCE/"serving-seed.tar.gz") as archive:
            archive.extractall(self.path, filter="data")

    def test_empty_and_single_opaque_path_stay_available(self):
        empty = cycle.run_cycle(self.path)
        self.assertEqual((empty["status"], empty["candidate_count"], empty["pathways"]), ("retained", 1, 0))
        self.assertEqual(list(self.path.iterdir()), [])
        store = RamAdmissions(self.path)
        contract = {"operation":"example"}
        store.admit(contract, ["fixture instruction"], {"teacher":"test"})
        result = cycle.run_cycle(self.path)
        self.assertIn("No checked numerical expression", result["reason"])
        self.assertEqual(store.lookup_execution(contract)["program"], ["fixture instruction"])
        self.assertEqual(head(self.path), START)

    def test_reference_and_changed_learning_deduplicate_and_preserve_controls(self):
        self.seed()
        initial = cycle.run_cycle(self.path, qualification_dir=self.reports)
        self.assertEqual(len({c["arena_sha256"] for c in initial["candidates"]}), initial["candidate_count"])
        self.assertEqual(initial["candidate_count"], 5)
        graph = initial["graph_comparison"]
        self.assertEqual((graph["reference_bytes"], graph["candidate_bytes"], graph["bytes_saved"]), (766, 752, 14))
        self.assertEqual((graph["basis"], graph["smallest_bytes"]), ("smallest verified", 752))
        self.assertGreater(graph["candidate_kernel_ns"], 0)
        self.assertEqual(initial["pathways"], 15)
        for row in initial["candidates"]:
            self.assertTrue(row["equivalent"])
            self.assertEqual((row["roots_verified"], row["numeric_probes"]), (15, 20))
            self.assertGreater(row["median_root_kernel_ns"], 0)
        self.assertEqual(initial["source"], source_identity(self.path))
        self.assertIn("independent packed-size", initial["reason"])
        self.assertEqual(initial["deployment"], {})
        self.assertEqual(initial["proposed_layout"], graph["smallest_layout"])
        RamAdmissions(self.path).admit({"operation":"new"}, ["observed"], {"teacher":"test"})
        changed = cycle.run_cycle(self.path)
        self.assertEqual(changed["pathways"], 16)
        self.assertEqual(changed["graph_comparison"]["basis"], "smallest verified")
        self.assertIn("independent packed-size", changed["reason"])
        self.assertEqual((changed["selected"], changed["published"], changed["head_after"]), ("incumbent",False,START))

    def test_calendar_contract_without_operation_survives_shared_candidate_scan(self):
        self.seed()
        store = RamAdmissions(self.path)
        calendar = {"domain": "calendar", "reference": "tomorrow", "offset_days": 1,
                    "format": "weekday_iso", "arguments": ["utc_instant", "iana_zone"]}
        store.admit(calendar, ["calendar_result"], {"teacher": "fixture"})
        record = store.lookup_execution(calendar)
        result = cycle.run_cycle(self.path)
        self.assertGreater(result["candidate_count"], 1)
        self.assertTrue(all(c["equivalent"] and c["roots_verified"] == 16 for c in result["candidates"]))
        self.assertEqual(store.lookup_execution(calendar), record)

    def test_foreground_or_ram_interruption_cannot_activate(self):
        self.seed()
        count = 0
        def check():
            nonlocal count
            count += 1
            if count == 40:
                raise InterruptedError("foreground")
        with self.assertRaises(InterruptedError):
            cycle.run_cycle(self.path, check=check)
        self.assertEqual(head(self.path), START)

    def test_source_change_between_validation_and_use(self):
        self.seed()
        read = cycle.source_identity
        with patch.object(cycle, "source_identity", side_effect=[read(self.path), "changed"]):
            with self.assertRaises(StaleGeneration):
                cycle.run_cycle(self.path)
        self.assertEqual(head(self.path), START)

    def test_corrupt_missing_and_self_issued_study_fail_closed(self):
        self.seed()
        cycle.run_cycle(self.path, qualification_dir=self.reports)
        self.reports.mkdir()
        shutil.copy2(cycle.REFERENCE/"decision.json", self.reports)
        (self.reports/"results.json").write_text("{}")
        rejected = cycle.run_cycle(self.path, qualification_dir=self.reports)
        self.assertIn("historical", rejected["reason"])
        (self.reports/"decision.json").write_text("not json")
        self.assertIn("Invalid", cycle.run_cycle(self.path, qualification_dir=self.reports)["reason"])
        with self.assertRaisesRegex(ValueError, "outside"):
            cycle.run_cycle(self.path, qualification_dir=self.path/"studies")
        self.assertEqual(head(self.path), START)

    def test_qualifier_uses_snapshot_and_discards_receipt_if_learning_advances(self):
        spec = importlib.util.spec_from_file_location("qualifier", ROOT/"scripts/qualify-sleep-deployment.py")
        qualifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(qualifier)
        with self.assertRaisesRegex(ValueError, "no challenger"):
            qualifier.qualify(self.path, self.reports, 2, lambda: None)
        self.seed()
        source = source_identity(self.path)
        def change_source(command, logfile, check, *, deployment=False):
            snapshot = Path(command[command.index("--store")+1])
            self.assertNotEqual(snapshot, self.path)
            self.assertEqual(source_identity(snapshot), source)
            output = Path(command[command.index("--output")+1])
            output.write_text(json.dumps({"source":source, "eligible":False}))
            if output.name == "decision.json":
                RamAdmissions(self.path).admit({"operation":"new"}, ["observed"], {"teacher":"test"})
        with patch.object(qualifier, "measure", side_effect=change_source):
            with self.assertRaises(StaleGeneration):
                qualifier.qualify(self.path, self.reports, 2, lambda: None)
        self.assertEqual(list(self.reports.iterdir()), [])
        self.assertEqual(head(self.path),START)

    def make_bundle(self, rejected_first=False):
        # Synthetic timings exercise the rule; the source, images and frozen panel use a disposable real seed.
        self.seed()
        observed = cycle.run_cycle(self.path, qualification_dir=self.reports)
        self.reports.mkdir()
        baseline = next(r for r in observed["candidates"] if r["layout"] == "local")
        baseline_id = "direct:local"
        source = observed["source"]
        samples, setup, sealed, rows = {}, {}, {}, []
        archive_checks = json.loads((cycle.REFERENCE/"results.json").read_bytes())["checks"]["sealed"]
        for r in observed["candidates"]:
            key = "direct:" + r["layout"]
            samples[key] = [100.] * 128
            setup[key] = dict(logical_roots=r["roots_verified"], public_workloads=4)
            qualifies = r["image_bytes"] < baseline["image_bytes"]
            if qualifies:
                sealed[key] = archive_checks
            rows.append(dict(id=key, layout=r["layout"], arm="direct", packed_bytes=r["image_bytes"],
                             arena_sha256=r["arena_sha256"], preflight_passed=True, sealed_passed=qualifies,
                             public_p95_us=100., eligible=qualifies))
        limit = 105.
        ranks = cycle.ranked_challengers(rows, baseline_id, limit)
        primary = dict(selection_policy=cycle.SELECTION_POLICY, source=source, baseline_layout=baseline["layout"],
                       baseline_arena_sha256=baseline["arena_sha256"], baseline_serving_mode="growing",
                       native_library_sha256=sha256(cycle.library_path().read_bytes()).hexdigest(), candidates=rows,
                       protocol=dict(calibration_us=[100.]*5, tolerance=.05, blocks=128,
                                     workload_sha256=sha256((cycle.REFERENCE/"workload.json").read_bytes()).hexdigest(),
                                     holdout_sha256=sha256((cycle.REFERENCE/"sealed.json").read_bytes()).hexdigest()),
                       summary=dict(winner=ranks[0]["id"], ranked=[r["id"] for r in ranks], baseline_id=baseline_id,
                                    p95_limit_us=limit), measurements=dict(public_us=samples),
                       checks=dict(public_setup=setup, by_candidate=sealed))
        payload = json.dumps(primary).encode()
        (self.reports/"results.json").write_bytes(payload)
        digest = sha256(payload).hexdigest()

        def attempt(candidate, latency):
            profiles = {}
            for arm, mode, count in (("baseline","growing",4), ("candidate","leased",4), ("switch","switch",1)):
                timing = 100. if arm == "baseline" else latency
                arn = None if arm == "baseline" else candidate["arena_sha256"]
                cases = {"pair":{"test":"pair"}, "equality":{"test":"equality"}}
                profiles[arm] = [dict(mode=mode, arena_sha256=arn, traced=i==3, teacher_positions=0,
                                      public_p95_us=timing, public_us=[timing]*128, cases=cases if not i else {},
                                      foreground=dict(protocol=cycle.FOREGROUND_PROTOCOL, marker_advanced=True,
                                                      idle_before=True, idle_after=True, timed_requests=128))
                                 for i in range(count)]
            return dict(selected_shadow=candidate["id"], selected_arena_sha256=candidate["arena_sha256"],
                        baseline_serving_mode="growing", profiles=profiles, p95_limit_us=limit,
                        measured=dict(baseline=dict(public_p95_us=100.), candidate=dict(public_p95_us=latency)),
                        gates=dict(behavior=True, source_stable=True, packed_size=True, tail_latency=latency<=limit),
                        eligible=latency<=limit)

        selected = ranks[1 if rejected_first else 0]
        panel_count = len(archive_checks) + 2
        q = dict(selection_policy=cycle.SELECTION_POLICY, source=source, arena_sha256=selected["arena_sha256"],
                 baseline_arena_sha256=baseline["arena_sha256"], baseline_packed_bytes=baseline["image_bytes"],
                 candidate_packed_bytes=selected["packed_bytes"], primary_sha256=digest,
                 heldout_cases=panel_count, heldout_passed=panel_count, regressions=0,
                 candidate_p95_us=100., limit_p95_us=limit, release_checkpointed=False)
        return dict(attempt(selected, 100.), source=source, fixture=False, selection_policy=cycle.SELECTION_POLICY,
                    baseline_head=START, runtime_sha256=cycle.runtime_identity(),
                    baseline_arena_sha256=baseline["arena_sha256"], primary_report_sha256=digest,
                    publication_qualification=q, foreground_protocol=cycle.FOREGROUND_PROTOCOL,
                    deployment_attempts=[attempt(ranks[0],120.)] if rejected_first else [])

    def evaluate_bundle(self, decision):
        (self.reports/"decision.json").write_text(json.dumps(decision))
        return cycle.run_cycle(self.path, qualification_dir=self.reports)

    def test_verified_smallest_can_publish_even_with_worse_runtime_memory(self):
        d = self.make_bundle()
        # The receipt omits memory in all other workers. The measured candidate may use arbitrarily more.
        d["measured"]["candidate"].update(accounted_resident_bytes=10**9, pss_bounds=[10**9, 2*10**9])
        for w in d["profiles"]["candidate"]:
            w.update(heap_delta=10**9, rss_delta=10**9, native_bytes=10**6)
        for field, stale in (("runtime_sha256","stale"), ("baseline_head",dict(START,revision=8)),
                             ("primary_report_sha256","0"*64)):
            with self.subTest(field=field):
                self.assertFalse(self.evaluate_bundle(dict(d, **{field:stale}))["published"])
        bad = deepcopy(d)
        bad["profiles"]["candidate"][0]["public_us"] = [200.] * 128
        self.assertFalse(self.evaluate_bundle(bad)["published"])
        bad = deepcopy(d)
        bad["publication_qualification"]["candidate_packed_bytes"] += 1
        self.assertFalse(self.evaluate_bundle(bad)["published"])
        bad = deepcopy(d)
        bad["profiles"]["candidate"][3]["arena_sha256"] = "0"*64
        self.assertFalse(self.evaluate_bundle(bad)["published"])
        result = self.evaluate_bundle(d)
        self.assertTrue(result["published"], result["reason"])
        self.assertEqual(result["proposed_layout"], result["selected"])
        self.assertEqual(result["graph_comparison"]["candidate_bytes"],752)
        self.assertEqual(head(self.path)["revision"],1)
        repeated = self.evaluate_bundle(d)
        self.assertFalse(repeated["published"])
        self.assertEqual(repeated["graph_comparison"]["reference_bytes"], 752)
        self.assertIn("incumbent packed graph", repeated["reason"])

    def test_next_smallest_requires_an_independently_failed_smaller_attempt(self):
        d = self.make_bundle(rejected_first=True)
        self.assertFalse(self.evaluate_bundle(dict(d,deployment_attempts=[]))["published"])
        bogus = deepcopy(d)
        bogus["deployment_attempts"][0]["gates"]["tail_latency"] = True
        self.assertFalse(self.evaluate_bundle(bogus)["published"])
        result = self.evaluate_bundle(d)
        self.assertTrue(result["published"], result["reason"])
        self.assertEqual(result["selected"], d["selected_shadow"].split(":")[1])
        self.assertGreater(result["graph_comparison"]["candidate_bytes"], 752)
        old = self.evaluate_bundle(d)
        self.assertFalse(old["published"])
        self.assertIn("incumbent", old["reason"])
        self.assertEqual(old["graph_comparison"]["reference_bytes"], result["graph_comparison"]["candidate_bytes"])


if __name__ == "__main__":
    unittest.main()
