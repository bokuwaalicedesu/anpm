"""Inspect an isolated copy of verified integer and duration records in the native desktop."""
from pathlib import Path
import json
import importlib.util
import shutil
import sys
from tempfile import TemporaryDirectory
import tkinter as tk

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
sys.path.insert(0,str(REPO/"scripts"))
from moc_memory_desktop import MemoryView, RamAdmissions

spec=importlib.util.spec_from_file_location("cap",HERE.parents[1]/"2026-12-12-scene-router-transfer"/"verify-native-memory.py")
cap=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cap)


def read(path):
    return json.loads(path.read_bytes())


def check(root, source):
    store = RamAdmissions(source)
    view = MemoryView(root, REPO/"docs"/"experiments", database=store)
    view.show()
    root.update()
    summaries=[]
    for record in view.projection.records:
        if record.contract.get("policy") not in ("duration-remainder.v1","discrete-integer-language.v1"):
            continue
        assert record.decoded and record.step_count and not record.decoded.get("error"), record.contract
        summaries.append(dict(operation=record.contract["operation"],title=record.title,
                              labels=[row["label"] for row in record.decoded["nodes"]]))
        assert all(len(row['label'])<25 for row in record.decoded['nodes'])
    assert len(summaries)>=6
    for family, filename, sid in [
            ("power_digit","integers","S145"), ("multiple","integers","S131"),
            ("two_period_remainder","interval","S138")]:
        event = next(e for e in read(HERE/(filename+"-targets.after.json"))["rows"] if e['case']['id']==sid)
        assert event["status"]=="local"
        cid=next(s['details']['receipt_contract_id'] for s in event["stages"] if s['name']=='admission')
        run=dict(event,accepted=True,contract_id=cid,prompt=event['case']['prompt'])
        rec=next(r for r in view.full_projection.records if r.contract.get('operation')==family)
        view.focus_path.set(rec.title); view.show()
        view.lesson.show_inference_result(run)
        root.update()
        assert len(view.lesson.lit)>=rec.step_count
        if family=='two_period_remainder':
            assert view.lesson.transfers
            view.focus_path.set(rec.title)
            view.show()
        assert rec.key in view.projection.nodes
        for mode in ("3D","2D"):
            view.set_mode(mode)
            view.select(rec.key)
            view.inspector.select(view.details.master)
            view.reset_camera()
            root.update()
            assert "Instruction bytes" in view.fields.get("1.0","end")
            cap.capture(root,HERE/"graphs"/f"{family}-{mode}.png",min_colors=8)
    (HERE/"graphs"/"verified.json").write_text(json.dumps(summaries,indent=2)+"\n")
    print(summaries)


if __name__=="__main__":
    (HERE/"graphs").mkdir(exist_ok=True)
    with TemporaryDirectory() as tmp:
        original = read(HERE.parent/"integers/nominate.json")["store"]
        source=Path(tmp)/"pathways"
        shutil.copytree(original,source)
        root=tk.Tk()
        root.geometry("1280x825")
        try:check(root,source)
        finally:root.destroy()
