"""Collect Inkling-authored questions and isolated solutions under the frozen wording protocol."""

from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4] / "scripts"))
from inkling import save_report
from moc_connected_teacher import request_teacher, valid_meter
from moc_ram_guard import require_headroom
from moc_repeated_choices import bind, conclusion


def main():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("Run with the training RAM supervisor")
    if os.getenv("ANPM_TEACHER_ADAPTER") != "native":
        raise RuntimeError("The protocol requires the native teacher")
    protocol = (HERE / "protocol.json").read_bytes()
    if sha256(protocol).hexdigest() != (HERE / "freeze.sha256").read_text().split()[0]:
        raise ValueError("Protocol checksum mismatch")
    settings = json.loads(protocol)
    rows = []
    source = json.loads((HERE.parent / "batch/row-75.json").read_bytes())
    if source["native_request"] != settings["source_native_id"]:
        raise ValueError("Wrong recorded source teacher")
    for case in settings["examples"]:
        require_headroom()
        question = settings["author_user"].format(source=source["prompt"], **case)
        row = {**case, "author_messages": [{"role":"system","content":settings["author_system"]},
                                            {"role":"user","content":question}]}
        for kind in ("author", "solution"):
            path = HERE / f"{case['id']}-{kind}.json"
            if path.exists():
                response = json.loads(path.read_bytes())["response"]
            else:
                response = request_teacher(row[f"{kind}_messages"], max_tokens=512 if kind=="author" else 768)
                save_report(path, {"utc":datetime.now(timezone.utc).isoformat(),"messages":row[f"{kind}_messages"],
                                   "response":response})
            if response["finish_reason"] != "eos" or not valid_meter(response) or not response.get("id"):
                raise ValueError(f"Incomplete native receipt for {case['id']} {kind}")
            row[kind] = response
            if kind == "author":
                row["prompt"] = response["answer"]
                row["solution_messages"] = [{"role":"system","content":settings["solver_system"]},
                                            {"role":"user","content":row["prompt"]}]
            require_headroom()
        expected = sum(1 for _ in product(range(case["choices"]), repeat=case["slots"]))
        frame = bind(row["prompt"])
        rows.append({"id":case["id"],"prompt":row["prompt"],"expected":expected,
                     "observed":conclusion(row["solution"]["answer"]),
                     "author_id":row["author"]["id"],"solution_id":row["solution"]["id"],
                     "binder":vars(frame) if frame else None})
    if len({r[k] for r in rows for k in ("author_id","solution_id")}) != 2*len(rows):
        raise ValueError("Teacher receipt IDs must be independent")
    save_report(HERE/"panel.json", rows)
    print([(r["id"],r["expected"],r["observed"],r["binder"]) for r in rows])

if __name__ == "__main__":
    main()
