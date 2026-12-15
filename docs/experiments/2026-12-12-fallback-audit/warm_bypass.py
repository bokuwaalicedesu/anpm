"""Compare a second Inkling bypass with cold admission and two admitted ANPM hits."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from urllib.request import ProxyHandler, build_opener

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import path_native_client
from moc_client import ask_moc, native_control
from moc_dendrite_handoff import resume
from moc_ram import RamAdmissions

ARCHIVE = HERE.parent / "2026-12-12-prompt-flow" / "examples.json"
ROLES = ("bypass_second", "learn", "hit", "changed_hit")


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def ids_digest(values):
    return digest(json.dumps(values, separators=(",", ":")))


def environment():
    url = os.environ.get("ANPM_NATIVE_URL", path_native_client.DEFAULT_URL)
    with build_opener(ProxyHandler({})).open(url + "/props", timeout=5) as response:
        props = json.load(response)
    rows = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                           "--format=csv,noheader"], capture_output=True, text=True, check=True)
    return dict(kernel=platform.release(), os=platform.freedesktop_os_release()["PRETTY_NAME"],
                python=platform.python_version(), gpu_driver_vram=rows.stdout.strip(),
                service=url, build=props["build_info"], engine=props["anpm_runtime"],
                model=props["model_path"], context=props["default_generation_settings"]["n_ctx"],
                slots=props["total_slots"], checkpoint_policy="always")


def request(role, prompt, clock, store):
    bypass = role.startswith("bypass")
    start = perf_counter_ns()
    if bypass:
        run = native_control(prompt, clock, general_text=True, live_calendar=True, max_tokens=1024)
    else:
        run = ask_moc(prompt, desktop_clock=clock, admissions_path=store, grounded=True, save=False)
    wall = (perf_counter_ns() - start) / 1e6
    raw = run if bypass else run.get("native")
    observation = dict(wall_ms=wall, route=run["route"], answer=run["answer"],
                       prompt_rows=run["prompt_rows"], decode_rows=run["decode_rows"],
                       cached_prompt_positions=None, checkpoints=len(list(store.path.glob("*.apm"))))
    if not bypass:
        observation["decision"] = run["admission"]["decision"]
        observation["stages"] = [[stage["name"], stage["status"]] for stage in run["stages"]]
        if "ordinary_wall_ms" in run:
            observation["within_request_native_wall_ms"] = run["ordinary_wall_ms"]
    if raw is not None:
        timings = raw["engine_timings"]
        observation.update(native_request=raw["id"], stop=raw["finish_reason"],
                           cached_prompt_positions=timings["cache_n"], http_ms=raw["elapsed_ms"],
                           engine_timings=timings, rendered_prompt_sha256=digest(raw["rendered_prompt"]),
                           prompt_ids_sha256=ids_digest(raw["native"]["prompt_ids"]),
                           sampled_ids_sha256=ids_digest([item["token_id"] for item in raw["tokens"]]))
    return observation


def check(block, archived):
    native_ref = archived["control"]["native"]
    for key in ("bypass_warmup", "bypass_second", "learn"):
        row = block[key]
        assert row["route"] == "inkling" and row["stop"] == "eos"
        assert row["cached_prompt_positions"] == 0
        assert row["prompt_rows"] == row["engine_timings"]["prompt_n"] == len(native_ref["prompt_ids"])
        assert row["decode_rows"] == len(native_ref["sampled_ids"]) - 1
        assert row["rendered_prompt_sha256"] == native_ref["rendered_prompt_sha256"]
        assert row["prompt_ids_sha256"] == ids_digest(native_ref["prompt_ids"])
        assert row["sampled_ids_sha256"] == ids_digest(native_ref["sampled_ids"])
        assert row["answer"] == native_ref["answer"]
    assert block["bypass_warmup"]["checkpoints"] == block["bypass_second"]["checkpoints"] == 0
    assert block["learn"]["decision"] == "admitted" and block["learn"]["checkpoints"] == 1
    for key, expected in (("hit", "220 litres."), ("changed_hit", "70.5 kg.")):
        row = block[key]
        assert row["route"] == "moc" and row["decision"] == "hit" and row["answer"].startswith(expected)
        assert row["prompt_rows"] == row["decode_rows"] == 0 and row["checkpoints"] == 1


def summarize(blocks, roles=ROLES):
    result = {}
    for role in roles:
        rows = [b[role] for b in blocks]
        times = [r["wall_ms"] for r in rows]
        values = dict(n=len(rows), wall_ms_median=median(times), wall_ms_min=min(times), wall_ms_max=max(times))
        for counter in ("prompt_rows", "decode_rows", "cached_prompt_positions"):
            totals = {row[counter] for row in rows}
            assert len(totals) == 1
            values[counter] = totals.pop()
        result[role] = values
    return result


@contextmanager
def cache_on_transport():
    # Change the payload in this standalone client process only. Retain the observer,
    # model, prompt, seed and budget. Ordinary ANPM runtime settings remain in force.
    original = path_native_client._post
    def with_cache(opener, url, payload):
        if url.endswith("/v1/chat/completions"):
            payload = dict(payload, cache_prompt=True)
        return original(opener, url, payload)
    path_native_client._post = with_cache
    try:
        yield
    finally:
        path_native_client._post = original


def prefix_probe(prompt, clock, store, reference):
    with cache_on_transport():
        rows = [request("bypass_cache_on", prompt, clock, store) for _ in range(2)]
    for row in rows:
        assert row["prompt_ids_sha256"] == reference["prompt_ids_sha256"]
        assert row["rendered_prompt_sha256"] == reference["rendered_prompt_sha256"]
        row["same_sampled_ids_as_cache_off"] = row["sampled_ids_sha256"] == reference["sampled_ids_sha256"]
        row["same_answer_as_cache_off"] = row["answer"] == reference["answer"]
    return dict(cache_prompt=True, server_restarted=False, calls=rows,
                setup="Following main trials; previous model call used the same prefix, cache_prompt=false. "
                      "Start-of-probe server and slot state are retained. Both requests use cache_prompt=true.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=5)
    options = parser.parse_args()
    if options.trials < 1:
        parser.error("Supply at least one trial.")
    archive = json.loads(ARCHIVE.read_text())
    matched = archive["control"]["prompt"]
    changed = archive["anpm_only"]["prompt"]
    clock = archive["reference_clock"]
    blocks = []
    report = dict(schema=1, started_utc=datetime.now(timezone.utc).isoformat(), environment=environment(),
                  prompts=dict(matched=matched, changed=changed), reference_clock=clock, trials=blocks,
                  protocol=dict(order=["bypass_warmup", *ROLES],
                                excluded=["bypass_warmup"], cache_prompt=False, temperature=0, seed=42,
                                token_budget=1024, archive_sha256=sha256(ARCHIVE.read_bytes()).hexdigest(),
                                timer="perf_counter_ns around each complete public Python call; ms. "
                                      "Store creation, output checks, UI, history persistence and the between-block worker join "
                                      "are outside. Each empty-store request includes sync-policy=always admission. "
                                      "Dendrite discovery may run concurrently. The first trial can initialize CPU handlers. "
                                      "Resident llama.cpp server, fixed order, one temporary store per trial."))
    for trial in range(1, options.trials + 1):
        with TemporaryDirectory(prefix="anpm-warmed-bypass-") as folder:
            store = RamAdmissions(Path(folder) / "pathways")
            assert not store.records()
            block = {"trial": trial}
            for role in report["protocol"]["order"]:
                block[role] = request(role, changed if role == "changed_hit" else matched, clock, store)
                row = block[role]
                print(trial, role, f'{row["wall_ms"]:.3f} ms', row["cached_prompt_positions"], flush=True)
            check(block, archive)
            blocks.append(block)
            pending = resume(store)
            if pending is not None:
                assert pending.result(timeout=60)
    report["summary"] = summarize(blocks)
    with TemporaryDirectory(prefix="anpm-prefix-reuse-") as folder:
        report["prefix_reuse_probe"] = prefix_probe(matched, clock, RamAdmissions(Path(folder)),
                                                   blocks[-1]["bypass_second"])
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    options.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
