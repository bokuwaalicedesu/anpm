#!/usr/bin/env python3
"""ANPM's local, JSON-speaking teacher client. Run from WSL with scripts/dev.sh."""

import argparse
import json
import sys
from pathlib import Path

from moc_admission import ram_admission_store
from moc_portable_teaching import (
    describe,
    export_store,
    get_result,
    import_store,
    offline_answer,
    submit_lesson,
    teach,
    train,
)


def document(filename):
    path = Path(filename)
    if path.stat().st_size > 262144:
        raise ValueError("Teaching document exceeds 256 KiB")
    return json.loads(path.read_bytes())


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store", help="ANPM checkpoint directory (default: configured persistent store)")
    actions = cli.add_subparsers(dest="action", required=True)
    actions.add_parser("describe", help="Show capabilities, teaching instructions and JSON schemas")
    for name in ("teach", "train", "submit"):
        cmd = actions.add_parser(name)
        cmd.add_argument("capability")
        cmd.add_argument("lesson_id", help="Stable ID for this request and its retries")
        cmd.add_argument("--expected-generation", type=int)
        if name == "train":
            cmd.add_argument("--attempts", default=3, type=int)
        if name == "teach":
            cmd.add_argument("--revise", help="Earlier withheld lesson ID for verifier feedback")
        if name == "submit":
            cmd.add_argument("--proposal", required=True, help="Path to JSON proposal")
            cmd.add_argument("--receipt", required=True, help="Path to JSON teacher receipt")
    actions.add_parser("result").add_argument("lesson_id")
    actions.add_parser("ask", help="Run a supported composition with teacher access disabled").add_argument(
        "prompt"
    )
    actions.add_parser("export").add_argument("archive")
    actions.add_parser("import", help="Restore into a fresh --store directory").add_argument("archive")
    return cli


def main():
    args = parser().parse_args()
    if args.action == "import":
        if not args.store:
            raise ValueError("Import requires an explicit destination directory via --store")
        return import_store(args.archive, args.store)
    store = ram_admission_store(args.store)
    if args.action == "describe":
        return describe(store)
    if args.action == "train":
        return train(
            store,
            args.capability,
            args.lesson_id,
            expected_generation=args.expected_generation,
            attempts=args.attempts,
        )
    if args.action == "teach":
        return teach(
            store,
            args.capability,
            args.lesson_id,
            expected_generation=args.expected_generation,
            revise=args.revise,
        )
    if args.action == "submit":
        return submit_lesson(
            store,
            args.capability,
            args.lesson_id,
            document(args.proposal),
            document(args.receipt),
            expected_generation=args.expected_generation,
        )
    if args.action == "result":
        return get_result(store, args.lesson_id)
    if args.action == "export":
        return export_store(store, args.archive)
    return offline_answer(store, args.prompt)


if __name__ == "__main__":
    try:
        result = main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}), file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(2 if result.get("status") in {"withheld", "deferred", "unknown", "pending", "observed"} else 0)
