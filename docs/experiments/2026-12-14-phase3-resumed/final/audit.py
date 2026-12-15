"""Repeat a frozen public-stream panel on a copy of the fully activated personal store."""

import json
import os
import shutil
import sys
import subprocess
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from collections import Counter
from statistics import median
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import status
from inkling import save_report

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIVE = Path.home() / ".local/state/anpm/pathways"
SNAP = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed/fully-activated"


def read(f):
    return json.loads(f.read_bytes())


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def filemap(base, patterns):
    return {
        str(f.relative_to(base)): digest(f)
        for pattern in patterns
        for f in sorted(base.glob(pattern))
    }


def check_inputs():
    order = [i for i in range(129, 194) if i != 137]
    inputs, steps, raw = {}, {}, {}
    for batch in read(ROOT / "both-streams.json")["batches"]:
        folder = ROOT / batch
        for name, prefix in [("S", "repeat-"), ("F", "")]:
            panel = folder / ("repeat.json" if name == "S" else "fresh.json")
            obs = folder / f"{prefix}after.json"
            r = read(obs)
            assert digest(panel) == r["panel_sha256"] and not r["socket_attempts"]
            assert read(panel) == [v["case"] for v in r["rows"]]
            for p in (panel, obs):
                raw[str(p.relative_to(ROOT))] = digest(p)
            for e in r["rows"]:
                x = e["case"]
                code = name + str(x["ordinal"])
                assert code not in inputs
                inputs[code] = dict(id=code, ordinal=x["ordinal"], prompt=x["prompt"])
                steps[code] = dict(
                    status=e["status"], ms=e["ms"], file=str(obs.relative_to(ROOT))
                )
    ordered = [inputs[k + str(i)] for i in order for k in ("S", "F")]
    assert len(ordered) == len(inputs) == 128
    targets = {}
    for f in ("integers", "interval", "relative"):
        source = ROOT / "independent" / (f + "-targets.json")
        assert read(source.with_suffix(".freeze.json"))["panel_sha256"] == digest(
            source
        )
        raw[str(source.relative_to(ROOT))] = digest(source)
        for e in read(source):
            assert e["prompt"] == inputs[e["id"]]["prompt"]
            targets[e["id"]] = e["answer"]
    assert len(targets) == 8
    return ordered, steps, raw, targets


def freeze():
    items, steps, raw, targets = check_inputs()
    panel = HERE / "inputs.json"
    assert not panel.exists()
    save_report(panel, items)
    save_report(
        HERE / "panel.freeze.json",
        dict(
            utc=datetime.now(timezone.utc).isoformat(),
            inputs_sha256=digest(panel),
            item_count=len(items),
            sources=raw,
            targets=targets,
        ),
    )
    print("Wrote", len(items), "prompts, no reference outputs in the input panel.")


def collect():
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    require_headroom()
    assert not (HERE / "offline.json").exists()
    _, _, raw, _ = check_inputs()
    manifest = read(HERE / "panel.freeze.json")
    assert manifest["sources"] == raw and manifest["inputs_sha256"] == digest(
        HERE / "inputs.json"
    )

    def artifacts(path):
        return filemap(
            path, ("*.apm", "context-links/*.acl", "router-teaching-v1/*.bin")
        )

    prior = artifacts(LIVE)
    shutil.copytree(LIVE, SNAP)
    assert artifacts(SNAP) == prior == artifacts(LIVE)
    store = RamAdmissions(SNAP)
    worker = status(SNAP)
    memory = store.measure(scene_disk=True)
    assert not memory["checkpoint_errors"] and not worker["pending"]
    code = filemap(Path("scripts"), ["*.py"])
    save_report(
        HERE / "snapshot.json",
        dict(
            path=str(SNAP),
            evidence=prior,
            memory=memory,
            code=code,
            policy_generation=worker["generation"],
            rules=worker["rules"],
            pending=worker["pending"],
        ),
    )
    env = {
        **os.environ,
        "PARENT_NET": os.readlink("/proc/self/ns/net"),
        "ANPM_SLEEP_GENERATIONS": "off",
        "ANPM_AUTO_SLEEP": "off",
        "ANPM_TEACHER_ADAPTER": "disconnected",
    }
    command = [
        "unshare",
        "-Urn",
        "--",
        sys.executable,
        "scripts/probe-phase3-batch.py",
        str(HERE / "inputs.json"),
        str(SNAP),
        str(HERE / "offline.json"),
    ]
    subprocess.run(command, env=env, check=True)
    assert artifacts(LIVE) == prior and artifacts(SNAP) == prior
    assert code == filemap(Path("scripts"), ["*.py"])


def check(event, expected):
    q = event["case"]
    if q["ordinal"] == 187:
        steps = [r["details"] for r in event["stages"] if r["name"] == "relative_price"]
        if len(steps) != 1:
            return False
        price, m = (500, 3) if q["id"] == "S187" else (185, 4)
        layer = steps[0]
        fields = layer.get("locations", [])
        words = [q["prompt"][lo:hi] for lo, hi in fields]
        return (
            len(words) == 2
            and words[0] == str(price)
            and words[1] in (str(m), {3: "three", 4: "four"}[m])
            and q["prompt"][: fields[0][0]].endswith("$")
            and layer["roles"] == dict(known_price=price, multiplier=m)
            and layer["result_cents"] == 100 * expected
            and layer["second_price"] == price * m
            and event["answer"] in ("$" + str(expected), "$" + str(expected) + ".00")
        )
    sys.path.insert(0, str(ROOT / "independent"))
    from grade import check_roles, value

    return check_roles(event) is True and value(event["answer"]) == expected


def grade_report():
    inputs, steps, parts, targets = check_inputs()
    frozen = read(HERE / "panel.freeze.json")
    data = read(HERE / "offline.json")
    assert frozen["sources"] == parts and frozen["targets"] == targets
    assert (
        frozen["inputs_sha256"] == data["panel_sha256"] == digest(HERE / "inputs.json")
    )
    assert not data["socket_attempts"]
    assert [r["case"] for r in data["rows"]] == inputs
    rows = []
    for event in data["rows"]:
        k = event["case"]["id"]
        assert event["status"] in ("deferred", "local")
        assert not event["prompt_rows"] and not event["decode_rows"]
        answer = None
        formula = []
        if event["status"] == "deferred":
            verdict = "Needs teacher"
        else:
            answer = event["answer"]
            formula = [
                r
                for r in event["stages"]
                if r["name"]
                in ("duration_equation", "discrete_equation", "relative_price")
            ]
            verdict = (
                "Review unmatched answer"
                if k not in targets
                else "Verified local answer"
                if check(event, targets[k])
                else "Wrong or unverified answer"
            )
        rows.append(
            dict(
                id=k,
                ordinal=event["case"]["ordinal"],
                status=event["status"],
                before=steps[k],
                answer=answer,
                ms=round(event["ms"], 3),
                reason=event.get("reason"),
                grade=verdict,
                expected=targets.get(k),
                variant=event.get("variant"),
                calculation=formula,
            )
        )
    aggregate = {}
    for prefix, name in [("S", "original"), ("F", "changed")]:
        subset = [r for r in rows if r["id"].startswith(prefix)]

        def latency(which):
            vals = [r["ms"] for r in subset if r["status"] == which]
            return round(median(vals), 3) if vals else None

        aggregate[name] = dict(
            n=len(subset),
            after_window=dict(Counter(x["before"]["status"] for x in subset)),
            final=dict(Counter(x["grade"] for x in subset)),
            served=[r["id"] for r in subset if r["status"] == "local"],
            median_local_ms=latency("local"),
            median_defer_ms=latency("deferred"),
        )
    raw = HERE / "offline.json"
    report = dict(
        scope="Offline post-intervention check of the same exposed sources and their initially frozen paired challenges.",
        offline_sha256=digest(raw),
        panel_sha256=frozen["inputs_sha256"],
        checkpoint_sha256=digest(HERE / "snapshot.json"),
        namespace=data["network_namespace"],
        socket_attempts=len(data["socket_attempts"]),
        aggregate=aggregate,
        target_cases={r["id"]: r for r in rows if r["id"] in targets},
        rows=rows,
    )
    out = HERE / "summary.json"
    if "verify" in sys.argv:
        assert read(out) == report
    else:
        save_report(out, report)
    print(json.dumps(aggregate, indent=2))
    assert all(r["grade"] in ("Needs teacher", "Verified local answer") for r in rows)


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "freeze":
        freeze()
    elif command == "audit":
        collect()
        grade_report()
    elif command in ("grade", "verify"):
        grade_report()
    else:
        raise SystemExit("Expected freeze, audit, grade, or verify")
