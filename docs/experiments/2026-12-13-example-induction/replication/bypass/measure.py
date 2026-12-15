"""Run with PYTHONPATH=scripts bash scripts/dev.sh run python PATH/measure.py OUTPUT_DIR."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from time import perf_counter_ns

from path_native_client import ask

here = Path(__file__).resolve().parent
study = here.parent
dest = Path(sys.argv[1]).resolve()
dest.mkdir(exist_ok=True, parents=True)
paths = [dest / name for name in ("warmup.json", "scored.json", "comparison.json")]
if any(p.exists() for p in paths):
    raise SystemExit("Choose an empty output directory to retain previous observations")
panel = json.loads((study / "panel.json").read_text())
case = next(row for row in panel["supported"] if row["id"] == "T1")
lesson = (study / "lesson.txt").read_text().strip()
prompt = case["prompt"]
messages = [{"role": "system", "content": lesson}, {"role": "user", "content": prompt}]
payload_id = hashlib.sha256(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()
prior = json.loads((study / "after.json").read_text())
anpm = next(row for row in prior["results"] if row["id"] == case["id"])
expected = f'{case["total_cents"] // 100}.{case["total_cents"] % 100:02}'
runs = []
for label, path in zip(("warmup", "scored"), paths[:2]):
    start = perf_counter_ns()
    trace = ask(prompt, namespace="example-induction-lunet-native-control", mode="control",
                base_url="http://127.0.0.1:18769", pieces=False, save=False, max_tokens=1024,
                messages=messages)
    wall_ms = (perf_counter_ns() - start) / 1e6
    if trace["response_model"] != "anpm-inkling-2-mini" or trace["route"] != "inkling":
        raise ValueError("Unexpected response engine")
    observed = re.findall(r"\$\s*(\d+(?:\.\d{2})?)\b", trace["answer"])
    graded = bool(observed) and observed[-1] == expected and trace["finish_reason"] != "limit"
    record = {"pass": label, "wall_ms": wall_ms, "messages_sha256": payload_id, "messages": messages, "trace": trace}
    path.write_text(json.dumps(record, indent=2) + "\n")
    runs.append({"pass": label, "wall_ms": wall_ms, "http_ms": trace["elapsed_ms"],
                 "prompt_positions": trace["prompt_rows"], "decode_positions": trace["decode_rows"],
                 "response_model": trace["response_model"], "route": trace["route"],
                 "reason": trace["finish_reason"], "answer": trace["answer"],
                 "expected_total": expected, "dollar_amounts_read": observed, "correct_total": graded})
assert runs[0]["pass"] == "warmup" and runs[1]["pass"] == "scored"
summary = {
    "case": "T1", "measured": datetime.datetime.now().astimezone().isoformat(),
    "messages_sha256": payload_id, "question": prompt, "inkling_system_context": lesson,
    "cache_prompt": False, "temperature": 0, "seed": 42, "max_tokens": 1024, "teacher": runs,
    "anpm_existing_trace": {"file": "../after.json", "case": "T1", "answer": anpm["public"]["answer"],
        "public_wall_ms": anpm["public_ms"], "inbound_api_ms": anpm["api_ms"],
        "prompt_positions": anpm["public"]["prompt_positions"], "decode_positions": anpm["public"]["decode_positions"],
        "correct": anpm["verified"], "teacher_calls": anpm["http"]["teacher_calls"]},
    "method": "Warm and score the identical native bypass request. Only the second request is counted. "
              "Model and runtime are warm while per-request cache_prompt is false. "
              "The teacher sees the fictional source lesson in the system message. "
              "ANPM previously learned and persisted the lesson and gets only the question. "
              "Both receive exactly the same user message. Wall time covers the caller of each public harness. "
              "The two measurements occurred separately. One observation per scored path."
}
paths[-1].write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
