"""Run the grounded prompts through real WSLg controls, using the installed durable ANPM."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest.mock import patch

from moc_grounded import bind, contract
from moc_memory_desktop import LIVE
from path_desktop import Desktop, enable_wslg_fonts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True, help="Study with the explicitly supplied PNG attachments")
    parser.add_argument("--output", type=Path, required=True, help="New verification JSON")
    parser.add_argument("--missing-image", action="store_true", help="Run just the oven request without its attachment and observe Inkling fallback")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file.")
    source = json.loads((args.study / "run.json").read_bytes())
    rows = source["phases"]["second"]
    if args.missing_image:
        rows = [row for row in rows if bind(row["prompt"])["domain"] == "oven"]
    images = {"oven": "oven.png", "museum": "museum.png", "radio": "radio.png"}
    enable_wslg_fonts()
    with TemporaryDirectory() as tmp:
        os.environ["ANPM_MOC_HISTORY"] = str(Path(tmp) / "history.jsonl")
        root = tk.Tk()
        app = Desktop(root)
        view = app.composition
        try:
            for row in rows:
                if not app.store.lookup(contract(bind(row["prompt"]))):
                    raise ValueError("Missing previously learned pathway for " + row["name"])
            start = app.store.measure()
            observed = []
            for row in rows:
                domain = bind(row["prompt"])["domain"]
                app.open_page("Inference")
                view.new_request(row["prompt"])
                png = images.get(domain)
                if png and not args.missing_image:
                    with patch("moc_attachment.filedialog.askopenfilename", return_value=str(args.study / png)):
                        view.attachment.pick.invoke()
                view.ask.invoke()
                deadline = time.monotonic() + 120
                while view.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.005)
                run = view.active
                expected = "inkling" if args.missing_image else "moc"
                if view.busy or not run or run.get("prompt") != row["prompt"] or run.get("route") != expected:
                    raise RuntimeError(f"Desktop did not complete on {expected}: {row['name']}")
                app.open_page("Memory")
                assert app.memory.source.get() == LIVE and app.memory.active_store is app.store
                observed.append({"id": row["id"], "name": row["name"], "prompt": row["prompt"],
                                 "route": run["execution_route"], "inkling_positions": run["prompt_rows"]+run["decode_rows"],
                                 "reason": run["reason"], "request_ms": run["elapsed_ms"], "evidence": run["evidence"],
                                 "teacher_stop": (run.get("native") or {}).get("finish_reason"), "answer": run["answer"]})
            result = {"store": str(app.store.path), "before": start, "after": app.store.measure(),
                      "method": "Six normal WSLg Run prompt actions. Each study PNG explicitly selected in Attach PNG. "
                                "The application looked up a live retail quote and used the real clock. "
                                "The diagnostic request history was isolated.", "cases": observed}
            if args.missing_image:
                result["method"] = "One normal WSLg Run prompt action on the admitted oven request with no attached PNG. The native fallback supplied the answer."
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
            print([(r["id"],r["route"],r["inkling_positions"]) for r in observed])
        finally:
            app.close()


if __name__ == "__main__":
    main()
