"""Drive the native Inference controls against a copy of the actual teacher-admitted pathways."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from moc_client import ask_moc
from moc_admission import ram_admission_store
from moc_desktop import CompositionView
from moc_transfer_learning import bind, serve

parser = argparse.ArgumentParser()
parser.add_argument("learned_store", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
first = "I have 43 apples and give 6 to a friend."

with tempfile.TemporaryDirectory() as scratch:
    store = Path(scratch) / "pathways"
    store.mkdir()
    for evidence in args.learned_store.glob("*.apm"):
        shutil.copyfile(evidence, store / evidence.name)
    session_store = ram_admission_store(store)
    assert serve(session_store, bind(first)), "A completed prior real teacher lesson is required."
    root = tk.Tk()
    root.title("ANPM · Conversation verification")
    root.geometry("1200x780")
    view = CompositionView(root, history=lambda: [], client=lambda q, **kw: ask_moc(q, admissions_path=session_store, save=False, **kw))
    if not view.conversation_on.get():
        view.conversation_switch.invoke()
    results = []

    def submit(prompt):
        view.set_prompt(prompt)
        view.ask.invoke()
        deadline = time.monotonic() + 20
        while view.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)
        assert not view.busy and view.active and view.active["prompt"] == prompt
        out = view.active
        results.append({k:out.get(k) for k in ("prompt", "answer", "conversation", "route", "elapsed_ms",
                                                "prompt_rows", "decode_rows", "foreground_teacher_calls")})
        results[-1].update(visible_route=view.route.cget("text"), visible_metrics=view.metric.cget("text"))
        assert out["prompt_rows"] == out["decode_rows"] == 0
        return out

    assert submit(first)["conversation"]["after"]["apples"]["value"] == 37
    view.clear.invoke()
    follow = submit("Then I give 5 of them to a friend.")
    assert follow["conversation"]["after"]["apples"]["value"] == 32
    assert follow["conversation"]["steps"][0]["source_turn"] == 1
    assert "32 apples" in submit("How many apples do I still have?")["answer"]
    view.new_chat.invoke()
    assert submit("Then I give 2 of them to a friend.")["conversation"]["clarification"]
    assert submit("I have 19 apples and give 4 to a friend.")["conversation"]["after"]["apples"]["value"] == 15
    root.destroy()

args.output.write_text(json.dumps(dict(interface="Tk CompositionView native buttons in WSLg",
                                        learned_store=str(args.learned_store),
                                        isolation="temporary copy of compact pathway records",
                                        events=results), indent=2) + "\n")
