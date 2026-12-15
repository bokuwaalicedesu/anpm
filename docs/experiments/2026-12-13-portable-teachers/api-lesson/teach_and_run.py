"""Submit the chat-authored third lesson over HTTP after the primary study closes."""

import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
QUESTION = (
    "Create a Python CLI for sticker sales with a fictional 6.25% add-on tax. "
    "Take unit price in cents and quantity. Show subtotal, tax and total. "
    "Use half-up cent rounding on the line."
)
LESSON = "codex-api-positional-receipt"
PROPOSAL = {"implementation": "ARGS ARITY PARSE NATURAL APPLY LABEL"}
# Origin is this chat. A model invocation ID or measured token usage is unavailable.
RECEIPT = {
    "id": "chat-authored-positional-cli-20261213",
    "teacher_identity": {"adapter": "anpm-teaching-api", "model": "Codex (this chat)"},
    "finish_reason": "stop",
    "answer": json.dumps(PROPOSAL),
    "usage": {"kind": "unavailable"},
}


def save(folder, filename, data):
    with (folder / filename).open("x") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


def ask_api(base, path, body=None):
    req = Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=20) as response:
        return json.load(response)


def verify(folder):
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_admission import ram_admission_store

    assert os.readlink("/proc/self/ns/net") != os.environ["ANPM_EVALUATOR_HOST_NET"]
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", 18769)) != 0
    token = TEACHER_BLOCKED.set(True)
    try:
        t = perf_counter()
        request = ask_moc(QUESTION, admissions_path=ram_admission_store(folder / "store"), save=False)
        ms = (perf_counter() - t) * 1000
    finally:
        TEACHER_BLOCKED.reset(token)
    assert request["execution_route"] == "ANPM only"
    goods = request["goods_app"]
    assert [r["root"] for r in goods["roots"]] == ["math", "economics", "python"]
    assert request.get("foreground_teacher_calls", []) == []
    program = folder / "sticker-receipt.py"
    with program.open("x") as out:
        out.write(goods["source"])
    cases = [
        (["319", "6"], ["subtotal=1914", "tax=120", "total=2034"]),
        (["8", "1"], ["subtotal=8", "tax=1", "total=9"]),
        (["700", "0"], ["subtotal=0", "tax=0", "total=0"]),
        (["-3", "2"], None),
        (["319"], None),
        (["3.19", "6"], None),
    ]
    rows = []
    for args, expected in cases:
        proc = subprocess.run(
            [sys.executable, "-I", str(program), *args], capture_output=True, text=True, timeout=3
        )
        correct = (
            proc.returncode == 0 and proc.stdout.splitlines() == expected
            if expected is not None
            else proc.returncode != 0 and not proc.stdout
        )
        rows.append(
            dict(
                arguments=args,
                stdout=proc.stdout,
                stderr=proc.stderr,
                exit_code=proc.returncode,
                correct=correct,
            )
        )
    save(
        folder,
        "offline-run.json",
        dict(
            prompt=QUESTION,
            elapsed_ms=ms,
            route=request["execution_route"],
            roots=goods["roots"],
            links=goods["links"],
            teacher_calls=request["foreground_teacher_calls"],
            network_namespace=os.readlink("/proc/self/ns/net"),
            checks=rows,
        ),
    )
    assert all(row["correct"] for row in rows)
    print("Receipt app:", len(rows), "of", len(rows), "execution checks passed")


def main(folder, archive):
    from moc_portable_teaching import import_store

    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / "store"
    imported = import_store(archive, dest)
    save(folder, "opened.json", imported)
    env = {**os.environ, "ANPM_ROUTER_TEACHING": "off", "ANPM_AUTO_SLEEP": "off"}
    server = subprocess.Popen(
        [
            sys.executable,
            "-u",
            str(PROJECT / "scripts/moc_portable_server.py"),
            "--store",
            str(dest),
            "--port",
            "0",
        ],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        port = json.loads(server.stdout.readline())["port"]
        base = f"http://127.0.0.1:{port}/v1"
        before = ask_api(base, "/describe")
        assert before["generation"] == 2 and "receipt_cli" not in before["lessons"].values()
        payload = dict(
            lesson_id=LESSON,
            capability="receipt_cli",
            proposal=PROPOSAL,
            receipt=RECEIPT,
            expected_generation=2,
        )
        start = perf_counter()
        admission = ask_api(base, "/lessons", payload)
        elapsed = (perf_counter() - start) * 1000
        fetched = ask_api(base, "/lessons/" + LESSON)
        after = ask_api(base, "/describe")
        save(
            folder,
            "api-exchange.json",
            dict(
                before=before["lessons"],
                submitted=payload,
                admission=admission,
                http_round_trip_ms=elapsed,
                fetched=fetched,
                after=after["lessons"],
                generation=after["generation"],
            ),
        )
        assert fetched["status"] == "admitted" and after["generation"] == 3
    finally:
        server.terminate()
        server.wait(timeout=10)
    env["ANPM_EVALUATOR_HOST_NET"] = os.readlink("/proc/self/ns/net")
    subprocess.run(
        ["unshare", "-Urn", "--", sys.executable, str(Path(__file__).resolve()), "--verify", str(folder)],
        env=env,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("output", type=Path)
    parser.add_argument("archive", nargs="?", type=Path)
    args = parser.parse_args()
    if args.verify:
        verify(args.output.resolve())
    elif args.archive:
        main(args.output.resolve(), args.archive.resolve())
    else:
        parser.error("Pass an output directory and a two-lesson archive")
