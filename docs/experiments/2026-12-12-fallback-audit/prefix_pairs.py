"""Prime the server before each native arm and compare matched cache-enabled requests."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from warm_bypass import (ARCHIVE, RamAdmissions, cache_on_transport, environment, ids_digest,
                         request, resume, summarize)

SCORED = ("bypass_second", "learn")


def verify_pair(block, reference):
    for role in SCORED:
        row = block[role]
        assert row["prompt_ids_sha256"] == ids_digest(reference["prompt_ids"])
        assert row["rendered_prompt_sha256"] == reference["rendered_prompt_sha256"]
        assert row["sampled_ids_sha256"] == ids_digest(reference["sampled_ids"])
        assert row["route"] == "inkling" and row["answer"] == reference["answer"] and row["stop"] == "eos"
        assert row["cached_prompt_positions"] > 0
        assert row["prompt_rows"] == row["engine_timings"]["prompt_n"]
        assert row["prompt_rows"] + row["cached_prompt_positions"] == len(reference["prompt_ids"])
        assert row["decode_rows"] == len(reference["sampled_ids"]) - 1
    for key in ("prompt_rows", "decode_rows", "cached_prompt_positions"):
        assert block["bypass_second"][key] == block["learn"][key], f"Unmatched {key}"
    assert block["learn"]["decision"] == "admitted" and block["learn"]["checkpoints"] == 1
    assert block["hit"]["decision"] == "hit" and block["hit"]["checkpoints"] == 1
    assert block["hit"]["prompt_rows"] == block["hit"]["decode_rows"] == 0
    assert block["hit"]["answer"].startswith("220 litres.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=4)
    args = parser.parse_args()
    if args.pairs < 2 or args.pairs % 2:
        parser.error("Use a positive even number of pairs for balanced arm order.")
    archive = json.loads(ARCHIVE.read_text())
    prompt, clock = archive["control"]["prompt"], archive["reference_clock"]
    blocks = []
    report = dict(schema=1, started_utc=datetime.now(timezone.utc).isoformat(), environment=environment(),
                  prompts={"matched":prompt}, reference_clock=clock, trials=blocks,
                  protocol=dict(archive_sha256=sha256(ARCHIVE.read_bytes()).hexdigest(),
                                excluded=["prime_before_bypass_second", "prime_before_learn"],
                                cache_prompt=True, temperature=0, seed=42, token_budget=1024,
                                method="Alternating paired native arms. Each receives its own unscored "
                                       "identical, cache-enabled bypass primer immediately beforehand. "
                                       "One fresh ANPM per pair. Same-input ANPM hit follows the learning arm. "
                                       "Background discovery joined before next primer. Public call wall time "
                                       "includes binding, teacher call and synchronous admission when applicable; "
                                       "excludes UI, history persistence, setup and background-worker join. "
                                       "One new Python client process, same resident llama.cpp service."))
    with cache_on_transport():
        for i in range(args.pairs):
            order = SCORED if i % 2 == 0 else tuple(reversed(SCORED))
            block = dict(pair=i+1, arm_order=list(order), call_order=[])
            with TemporaryDirectory(prefix="anpm-hot-prefix-pair-") as folder:
                store = RamAdmissions(Path(folder) / "pathways")
                assert not store.records()
                for role in order:
                    prime = "prime_before_" + role
                    block[prime] = request("bypass_primer", prompt, clock, store)
                    block[role] = request(role, prompt, clock, store)
                    block["call_order"].extend([prime, role])
                    row = block[role]
                    print(i+1, role, f'{row["wall_ms"]:.3f} ms',
                          "cached/prompt/decode",row["cached_prompt_positions"],row["prompt_rows"],row["decode_rows"],
                          flush=True)
                    if role == "learn":
                        block["hit"] = request("hit", prompt, clock, store)
                        block["call_order"].append("hit")
                        pending = resume(store)
                        if pending is not None:
                            assert pending.result(timeout=60)
            blocks.append(block)
            verify_pair(block, archive["control"]["native"])
    report["summary"] = summarize(blocks, (*SCORED, "hit"))
    deltas = [b["learn"]["wall_ms"] - b["bypass_second"]["wall_ms"] for b in blocks]
    report["paired_learn_minus_bypass_ms"] = dict(samples=deltas, median=median(deltas),
                                                  minimum=min(deltas), maximum=max(deltas))
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
