"""Bounded program induction using synthetic teacher pairs, with no model or store."""
import unittest

from moc_induced_program import InductionError, LIMIT, describe, evaluate, synthesize


def series(fn, inputs):
    return [(x, fn(x)) for x in inputs]


class InducedPrograms(unittest.TestCase):
    def fit(self, fn, demos=(0, 16, 41), challenges=(1, 63), low=0, high=64):
        return synthesize(series(fn, demos), series(fn, challenges), minimum=low, maximum=high)

    def test_affine_family_and_compact_encoding(self):
        for slope, offset, op in ((0, 153, "constant"), (1, 0, "identity"), (7, 0, "affine"),
                                  (3, 19, "affine"), (-2, 140, "affine")):
            with self.subTest(slope=slope, offset=offset):
                fn = lambda x: slope * x + offset
                program, stats = self.fit(fn)
                self.assertEqual(describe(program), dict(minimum=0,maximum=64,operation=op,
                                                         factor=slope,offset=offset))
                self.assertEqual([evaluate(program, x) for x in range(65)], list(map(fn, range(65))))
                self.assertEqual(stats["candidate_count"], 127)
                self.assertEqual(stats["demo_survivors"], 1)
                self.assertLessEqual(stats["program_bytes"], 6)
                reversed_program, _ = self.fit(fn, (41, 16, 0), (63, 1))
                self.assertEqual(program, reversed_program)

    def test_floor_ceiling_and_offset(self):
        for fn, training, challenge, name in (
                (lambda x: x // 4, (0, 3, 4), (7, 63), "floor_divide"),
                (lambda x: -(-x // 4) + 120, (0, 1, 4), (5, 64), "ceil_divide")):
            with self.subTest(name=name):
                b, stats = self.fit(fn, training, challenge)
                self.assertEqual(describe(b)["operation"], name)
                self.assertEqual([evaluate(b, x) for x in range(65)], list(map(fn, range(65))))
                self.assertEqual(stats["challenge_survivors"], 1)

    def test_challenge_cannot_silently_select_a_different_rule(self):
        with self.assertRaisesRegex(InductionError, "refuted") as failure:
            self.fit(lambda x: -(-x // 4), (0, 4, 32), (1, 64))
        self.assertEqual(failure.exception.stats["demo_candidate"]["operation"], "floor_divide")
        self.assertEqual(failure.exception.stats["challenge_survivors"], 1)

    def test_matching_all_examples_can_still_leave_distinct_rules(self):
        with self.assertRaisesRegex(InductionError, "disagree") as failure:
            self.fit(lambda x: x // 4, (0, 16, 32), (48, 64))
        self.assertEqual(failure.exception.stats["challenge_survivors"], 2)
        self.assertEqual(failure.exception.stats["disagreement_input"], 1)

    def test_equivalent_rules_over_a_tiny_full_domain(self):
        program, stats = self.fit(lambda x: 7, (5, 7, 9), (6, 8), 5, 9)
        self.assertGreater(stats["challenge_survivors"], 1)
        self.assertEqual(describe(program)["operation"], "constant")
        self.assertEqual(evaluate(program, 8), 7)

    def test_unsupported_rules_and_inconsistent_observations(self):
        with self.assertRaisesRegex(InductionError, "No bounded integer rule"):
            self.fit(lambda x: x*x)
        with self.assertRaisesRegex(InductionError, "No bounded integer rule"):
            self.fit(lambda x: 33*x)
        with self.assertRaisesRegex(InductionError, "refuted"):
            synthesize([[0, 5], [5, 10], [30, 35]], [[60, 64], [61, 66]], minimum=0, maximum=64)

    def test_observation_integrity_and_coverage(self):
        train = [{"input": a, "output": a + 1} for a in (0, 4, 32)]
        challenges = [[31, 32], [64, 65]]
        result, _ = synthesize(train, challenges, minimum=0, maximum=64)
        self.assertEqual(evaluate(result, 33), 34)
        for demos, fresh in ((train[:2], challenges), (train, challenges[:1]), (train, [[4, 5], [63, 64]]),
                             (train + [train[0]], challenges), ([(1, 1), (2, 2), (3, 3)], [(4, 4), (5, 5)]),
                             (train, [[31,32], [31,99]]), (None, challenges), ([(1, 2)], None)):
            with self.subTest(demos=demos, fresh=fresh), self.assertRaises(InductionError):
                synthesize(demos, fresh, minimum=0, maximum=64)
        with self.assertRaisesRegex(InductionError, "midpoint"):
            self.fit(lambda x:x, (0, 20, 25), (31, 32))
        for value in (True, -1, 2.0, "2", 65, 2**31):
            with self.subTest(value=value), self.assertRaises(InductionError):
                synthesize(train, [[31, 32], [value, 5]], minimum=0, maximum=64)
        for value in (False, -1, 3.5, "12", 2**31):
            with self.subTest(value=value), self.assertRaises(InductionError):
                synthesize(train, [[31, value], [64, 65]], minimum=0, maximum=64)

    def test_domain_and_overflow_guards_cover_unseen_extrema(self):
        for lo, hi in ((False, 64), (-1, 10), (64, 4), (0, 3), (0, 4096), (LIMIT-5, LIMIT+1)):
            with self.subTest(lo=lo, hi=hi), self.assertRaises(InductionError):
                synthesize([], [], minimum=lo, maximum=hi)
        # The examples themselves fit 31 bits. At 32 an output would overflow.
        with self.assertRaisesRegex(InductionError, "No bounded integer rule"):
            self.fit(lambda x: LIMIT-31+x, (0, 10, 20), (29, 30), 0, 64)
        with self.assertRaisesRegex(InductionError, "No bounded integer rule"):
            self.fit(lambda x: 31-x, (0, 10, 20), (29, 30), 0, 64)
        low = LIMIT - 100
        b, _ = self.fit(lambda x:x, (low, low+5, LIMIT), (low+3, LIMIT-3), low, LIMIT)
        self.assertEqual(evaluate(b, LIMIT), LIMIT)
        for forbidden in (low-1, LIMIT+1, False, "12"):
            with self.subTest(forbidden=forbidden), self.assertRaises(InductionError):
                evaluate(b, forbidden)

    def test_decoder_rejects_noncanonical_packed_data(self):
        program, _ = self.fit(lambda x: x)
        for bad in (b"", bytearray(program), program+b"\x00", b"\x20\x00\x40",
                    b"\x18\x00\x40", b"\x12\x00\x40\x02", b"\x13\x00\x40\x00",
                    b"\x13\xff\xff\xff\xff\x0f\x40\x05", b"\x10\x80\x00\x40"):
            with self.subTest(bad=bad), self.assertRaises(InductionError):
                describe(bad)
