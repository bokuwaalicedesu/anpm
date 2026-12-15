"""Recompute every FP32 coordinate of a standalone Inkling ADD observation."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct


def verify(output_path):
    capture_bytes = output_path.read_bytes()
    trace = json.loads(capture_bytes)
    sample = trace["residual"]
    if sample["schema"] != "anpm.residual-add.v1" or sample["operation"] != "GGML_OP_ADD":
        raise ValueError("Unknown residual operation")
    phase = trace[sample["phase"]]
    visit = phase["visits"][sample["visit"]]
    digest = sample["model_sha256"]
    if (len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or
            not sample["source_request_id"] or sample["source_request_id"] != trace["source_request_id"] or
            any(sample[k] != phase[k] for k in ("token_id", "position")) or
            any(sample[k] != visit[k] for k in ("physical_layer", "loop_pass", "visit")) or
            sample["slot"] != visit["cache_index"]):
        raise ValueError("Residual identity differs from its outer trace")
    if Path(sample["file"]).name != sample["file"]:
        raise ValueError("Expected a sibling payload")
    payload = output_path.with_name(sample["file"]).read_bytes()
    magic, width = struct.unpack_from("<8sI", payload)
    if (magic != b"ANPMADD1" or width != sample["width"] or width == 0 or
            len(payload) != 12 + 12 * width):
        raise ValueError("Invalid residual vector layout or size")
    shape = sample["result"]["shape"]
    if (len(shape) != 4 or shape[0] != width or shape[1] < 1 or shape[2:] != [1, 1] or
            sample["result"]["op"] != "ADD"):
        raise ValueError("Invalid residual shape or backend operator")
    for key, stem in (("operand_a", "ffn_inp"), ("operand_b", "ffn_out"), ("result", "l_out")):
        row = sample[key]
        if (row["name"] != f'{stem}-{sample["slot"]}' or row["dtype"] != "f32" or
                row["shape"] != shape or row["sampled_row"] != shape[1] - 1):
            raise ValueError("Tensor metadata mismatch")
    vector = struct.Struct(f"<{width}f")
    a, b, observed = (vector.unpack_from(payload, 12 + i * vector.size) for i in range(3))
    mismatches = 0
    max_error = 0.0
    for x, y, value in zip(a, b, observed):
        if not all(map(math.isfinite, (x, y, value))):
            raise ValueError("Non-finite vector coordinate")
        rounded = struct.pack("<f", x + y)
        mismatches += rounded != struct.pack("<f", value)
        max_error = max(max_error, abs(struct.unpack("<f", rounded)[0] - value))
    if mismatches != sample["mismatched_fp32_bits"] or max_error != sample["max_absolute_error"]:
        raise ValueError("Backend and independent mismatch summaries disagree")
    return {"width": width, "mismatched_fp32_bits": mismatches, "max_absolute_error": max_error,
            "payload_bytes": len(payload), "payload_sha256": hashlib.sha256(payload).hexdigest(),
            "trace_sha256": hashlib.sha256(capture_bytes).hexdigest(),
            "model_sha256": digest, "source_request_id": sample["source_request_id"],
            "phase": sample["phase"], "token_id": sample["token_id"], "position": sample["position"],
            "slot": sample["slot"], "visit": sample["visit"], "physical_layer": sample["physical_layer"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    verified = verify(args.trace)
    print(json.dumps(verified, indent=2))
    raise SystemExit(1 if verified["mismatched_fp32_bits"] else 0)
