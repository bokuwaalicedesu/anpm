import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/experiments/2026-12-12-sleep-selection"
sys.path.insert(0, str(ROOT / "scripts"))
from moc_sleep import HEADER, candidates, discover, load_roots, match_at, pack

spec = importlib.util.spec_from_file_location("sleep_selection_study", HERE / "study.py")
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


scan_spec = importlib.util.spec_from_file_location("sleep_scan", ROOT / "scripts/consolidate-anpm.py")
scan_cli = importlib.util.module_from_spec(scan_spec)
scan_spec.loader.exec_module(scan_cli)


class SleepSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        tmp = Path(cls.work.name)
        cls.path = tmp / "snapshot"
        study.input_snapshot(None, cls.path)
        cls.lib = study.library(tmp)
        cls.roots = load_roots(cls.path)
        cls.groups = discover(cls.roots)

    def test_complete_population_preserves_all_ordinals_and_receipt_flags(self):
        snapshots = set()
        for names, nested in candidates(self.groups):
            blob, charges = pack(self.roots, self.groups, names, nested)
            snapshots.add(blob)
            store = study.ShadowStore(self.path, self.lib, blob)
            self.assertEqual(store.size, len(blob))
            self.assertGreaterEqual(store.capacity, store.size)
            for root in self.roots:
                self.assertEqual(store.raw(root.key), root.record)
            self.assertIsNone(store.raw(bytes(32)))
            self.assertEqual(
                sum(charges[k] for k in ("header", "directory", "helper_bank", "program_payload")),
                len(blob),
            )
        self.assertEqual(len(snapshots), 5)

    def test_signed_arithmetic_and_fee_roles_are_distinct(self):
        amount = self.groups["percentage_amount"][0]
        wrong_order = amount[:-1] + ((6, (3, 0)),)
        self.assertFalse(match_at(wrong_order, 0, amount))
        fraction = self.groups["rate_fraction"][0]
        fee_role = ((8, ()),) + fraction[1:]
        self.assertFalse(match_at(fee_role, 0, fraction))
        shape = self.groups["rate_fraction"][1]
        self.assertEqual(len({r.key for r, _, _ in shape}), 4)
        self.assertFalse(any(r.contract["operation"] == "flat_fee" for r, _, _ in shape))

    def test_bad_bank_reference_is_rejected_before_execution(self):
        blob, _ = pack(self.roots, self.groups, ["rate_fraction"])
        damaged = bytearray(blob)
        count, _ = HEADER.unpack_from(damaged)
        first_op = 8 + count * 40 + 2
        damaged[first_op] = 128  # helper zero refers to itself
        store = study.ShadowStore(self.path, self.lib, bytes(damaged))
        victim = self.groups["rate_fraction"][1][0][0]
        with self.assertRaisesRegex(ValueError, "Damaged"):
            store.raw(victim.key)

    def test_empty_store_inventories_and_refuses_in_store_reports(self):
        empty = Path(self.work.name) / "empty"
        empty.mkdir()
        report = scan_cli.scan(empty, lambda: None)
        self.assertFalse(report["published"])
        self.assertEqual(report["source_records"], 0)
        self.assertEqual(len(report["candidates"]), 1)
        with self.assertRaisesRegex(ValueError, "outside"):
            scan_cli.write_report(empty / "report", empty, report)
        self.assertEqual(list(empty.iterdir()), [])

    def test_unsupported_store_scans_without_teacher(self):
        import shutil

        folder = Path(self.work.name) / "one"
        folder.mkdir()
        row = next(r for r in self.roots if not r.pattern)
        shutil.copy2(self.path / (row.key.hex() + ".apm"), folder)
        report = scan_cli.scan(folder, lambda: None)
        self.assertEqual(report["qualified_numeric_roots"], 0)
        self.assertEqual(report["smallest_examined"]["helpers"], [])
        self.assertEqual(report["teacher_positions"], 0)

    def test_teacher_can_nominate_a_layout_outside_the_bounded_exhaustive_prefix(self):
        from moc_sleep import teacher_augmented_population

        groups = {str(i): None for i in range(12)}
        nomination = ["10", "11"]
        before = dict.fromkeys(candidates(groups))
        after = list(teacher_augmented_population(groups, [dict(executable=True, helpers=nomination)]))
        self.assertNotIn((tuple(nomination), False), before)
        self.assertIn((tuple(nomination), False), after)
        self.assertEqual(after[0], ((), False))
        self.assertEqual(len(after), 24)
