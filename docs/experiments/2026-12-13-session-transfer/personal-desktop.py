"""Repeat the native Inference experiment on the user's persistent store and save real teacher evidence."""
import json
from pathlib import Path
import sys
import time
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from moc_admission import admission_store
from moc_transfer_learning import bind, serve
from moc_desktop import CompositionView

store = admission_store()
q = "I have 8 apples and give 3 to a friend."
before = bool(serve(store, bind(q)))
root = tk.Tk()
root.title("ANPM · Live teacher and conversation verification")
root.geometry("1200x780")
view = CompositionView(root, history=lambda: [])
if not view.conversation_on.get():
    view.conversation_switch.invoke()
runs = []
report = dict(store=str(store.path), pathway_present_before=before,
              interface="Inference · Run prompt (WSLg Tk)", runs=runs)

def submit(prompt, value):
    view.set_prompt(prompt)
    started = time.perf_counter()
    view.ask.invoke()
    seen = None
    deadline = started + 300
    while view.busy and time.perf_counter() < deadline:
        root.update()
        if seen is None and "verifying transfer" in view.route.cget("text"):
            seen = dict(ms=round((time.perf_counter()-started)*1000, 2), answer=view.answer.get("1.0","end").strip())
            print("First visible", seen, flush=True)
        time.sleep(.01)
    assert not view.busy and view.active and view.active["prompt"] == prompt, view.status.cget("text")
    result = view.active
    runs.append(dict(result=result, visible_before_admission=seen, status=view.status.cget("text"),
                     visible_metrics=view.metric.cget("text"), visible_route=view.route.cget("text")))
    Path(__file__).with_suffix(".json").write_text(json.dumps(report, indent=2, default=str)+"\n")
    print(prompt, result.get("answer"), result.get("admission",{}).get("decision"), result.get("elapsed_ms"),flush=True)
    assert result["conversation"]["after"]["apples"]["value"] == value
    return result

try:
    first = submit(q, 5)
    assert before or (first["admission"]["decision"] == "admitted" and first["teacher_provider"] == "Inkling 2 Mini")
    assert serve(store,bind(q))
    view.clear.invoke()
    follow = submit("Then I give 2 of them to a friend.",3)
    assert follow["prompt_rows"] == follow["decode_rows"] == 0
    assert follow["conversation"]["steps"][0]["source_turn"] == 1
    view.clear.invoke()
    assert submit("How many apples do I have now?",3)["prompt_rows"] == 0
    view.new_chat.invoke()
    replay = submit("I have 29 apples and give 7 to a friend.",22)
    assert replay["decode_rows"] == replay["prompt_rows"] == 0
    report["pathway_present_after"] = bool(serve(store,bind(q)))
    Path(__file__).with_suffix(".json").write_text(json.dumps(report, indent=2, default=str)+"\n")
finally:
    root.destroy()
