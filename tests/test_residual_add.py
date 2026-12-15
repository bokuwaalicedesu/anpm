"""Exercise the binary verifier without a model or a GPU."""
import json
from pathlib import Path
import runpy
import struct
import tempfile
import unittest


verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/verify-residual-add.py"))["verify"]


class ResidualAddTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.trace = Path(directory.name) / "capture.json"
        self.blob = self.trace.with_suffix(".bin")
        # Includes a halfway sum rounded to even, exact cancellation, and -0 + -0.
        self.blob.write_bytes(struct.pack("<8sI9f", b"ANPMADD1", 3, 1, -2, -0., 2**-24, 2, -0., 1, 0, -0.))
        visit = dict(visit=1, physical_layer=1, loop_pass=None, cache_index=1)
        base = dict(token_id=6, position=17)
        residual = dict(schema="anpm.residual-add.v1", operation="GGML_OP_ADD", file=self.blob.name,
                        width=3, phase="decode", slot=1, source_request_id="offline-test", model_sha256="b"*64,
                        mismatched_fp32_bits=0, max_absolute_error=0, **base, **visit)
        for key, name in (("operand_a", "ffn_inp-1"), ("operand_b", "ffn_out-1"), ("result", "l_out-1")):
            residual[key] = dict(name=name, op="ADD", shape=[3,1,1,1], sampled_row=0, dtype="f32")
        self.trace.write_text(json.dumps(dict(source_request_id="offline-test", residual=residual,
                                             decode=dict(**base, visits=[None,visit]))))

    def test_round_to_fp32_before_bitwise_comparison(self):
        result = verify(self.trace)
        self.assertEqual((result["mismatched_fp32_bits"], result["max_absolute_error"]), (0, 0))

    def test_corrupt_coordinate_and_truncated_payload_rejected(self):
        original = self.blob.read_bytes()
        # Flip the sign of the final zero. Its absolute error is zero but the bits differ.
        self.blob.write_bytes(original[:-1] + b"\x00")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verify(self.trace)
        self.blob.write_bytes(original[:-1])
        with self.assertRaisesRegex(ValueError, "size"):
            verify(self.trace)

    def test_inconsistent_visit_rejected(self):
        data = json.loads(self.trace.read_bytes())
        data["residual"]["token_id"] += 1
        self.trace.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "identity"):
            verify(self.trace)
