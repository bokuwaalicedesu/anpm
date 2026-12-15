"""Install independently qualified evidence and check a fresh purchase in the personal store."""
import argparse
import json
import os
import subprocess
import sys

from acquire import api, serving
from grade import isolation, public_info, timing, verify_composition
from snapshot import HERE, PERSONAL, descriptor, dump, inventory

KEY = "inkling-counter-unit-v2"
OUT = HERE / "promotion"
PROMPT = "How much do 11 tessels cost at $1.25 per item?"
ORACLE = {"items": 77, "total_cents": 9625}


def ask_personal():
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED, ask_moc
    from moc_goods_apps import identifier
    from grade import service

    namespace = isolation()
    with service(PERSONAL) as port:
        allowed, blocked = [], []

        def audit(event, arguments):
            if event != "socket.connect":
                return
            addr = arguments[1]
            if isinstance(addr, tuple) and addr[:2] == ("127.0.0.1", port):
                allowed.append(addr)
                return
            blocked.append(str(addr))
            raise RuntimeError("Unexpected network request in disconnected inference")

        sys.addaudithook(audit)
        flag = TEACHER_BLOCKED.set(True)
        try:
            http, http_ms = timing(lambda: api(f"http://127.0.0.1:{port}/v1", "/ask", {"prompt": PROMPT}))
            store = ram_admission_store(PERSONAL)
            desktop, desktop_ms = timing(lambda: public_info(ask_moc(PROMPT, admissions_path=store, save=False)))
        finally:
            TEACHER_BLOCKED.reset(flag)
    correct = all(verify_composition(result, ORACLE, identifier("math")) for result in (http, desktop["discovery"] or {}))
    dump(OUT / "personal-answer.json", dict(prompt=PROMPT, independent_expected=ORACLE, correct=correct,
         http=http, desktop=desktop, http_ms=http_ms, desktop_ms=desktop_ms, namespace=namespace,
         teacher_socket_attempts=blocked, loopback_requests=allowed))
    if not correct or blocked:
        raise RuntimeError("Public personal inference did not independently reproduce the purchase")


def promote():
    from moc_goods_apps import identifier

    with serving(DONOR / "learned-store", True) as url:
        packet = api(url, "/discover/" + KEY + "/evidence")
    dump(OUT / "exported-evidence.json", packet)
    before = inventory(PERSONAL)
    if identifier("math") + ".apm" not in before:
        raise RuntimeError("Personal store lacks the existing compatible pricing graph")
    with serving(PERSONAL, True) as url:
        result = api(url, "/discover/import", packet)
        if result["status"] != "admitted":
            raise RuntimeError(result)
        first = inventory(PERSONAL)
        second = api(url, "/discover/import", packet)
        last = inventory(PERSONAL)
        listing = api(url, "/describe")["example_induction"]
    changes = dict(added={k: v for k, v in last.items() if k not in before},
                   changed=[k for k in before.keys() & last.keys() if before[k] != last[k]],
                   removed=sorted(before.keys() - last.keys()))
    dump(OUT / "promotion.json", dict(personal=str(PERSONAL), packet=descriptor(OUT / "exported-evidence.json"),
         before_count=len(before), after_count=len(last), before_bytes=sum(v["bytes"] for v in before.values()),
         after_bytes=sum(v["bytes"] for v in last.values()), changes=changes, admission=result, repeated=second,
         idempotent=(first==last and result==second), published=listing))
    if first != last or result != second or changes["changed"] or changes["removed"]:
        raise RuntimeError("Unexpected changes; inspect recorded state")
    print("Persistent checkpoint", len(before), "->", len(last), changes["added"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["promote", "test", "worker"])
    parser.add_argument("--lesson", choices=["tessel","lunet"], required=True)
    args = parser.parse_args()
    DONOR = HERE / ("repair" if args.lesson == "tessel" else "replication")
    OUT = OUT / args.lesson
    OUT.mkdir(parents=True, exist_ok=True)
    if args.lesson == "lunet":
        KEY = "inkling-final-transfer-03"
        PROMPT = "How much do 9 lunets cost at $2.35 per item?"
        ORACLE = {"items": 99, "total_cents": 23265}
    if args.stage == "promote":
        promote()
    elif args.stage == "test":
        env = dict(os.environ, ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"), ANPM_AUTO_SLEEP="off",
                   ANPM_ROUTER_TEACHING="off", ANPM_TOPIC_TEACHING="off", ANPM_TEACHER_ADAPTER="disconnected")
        subprocess.run(["unshare", "-Urn", "--", sys.executable, "-B", __file__, "worker", "--lesson", args.lesson], env=env, check=True)
    else:
        ask_personal()
