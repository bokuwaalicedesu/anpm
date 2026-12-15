"""Verify the newly admitted wording connections in both native graph modes."""
import sys
import json
import shutil
import tempfile
from pathlib import Path

from view_numeric import HERE, REPO, tk, cap, MemoryView, RamAdmissions, read


def check(root, source, sources):
    store = RamAdmissions(source)
    view = MemoryView(root, REPO/"docs"/"experiments", database=store)
    view.show()
    root.update()
    checked=[]
    for source_name, sid in sources:
        row=next(e for e in read(HERE/source_name)["rows"] if e["case"]["id"]==sid)
        assert row["status"]=="local"
        field=next(s["details"] for s in row["stages"] if "graph_contract_id" in s.get("details",{}))
        origin=field["reader_contract_id"]
        target=field["graph_contract_id"]
        run=dict(row,accepted=True,contract_id=origin,prompt=row["case"]["prompt"])
        view.lesson.show_inference_result(run)
        root.update()
        assert len(view.lesson.transfers)==1 and {origin,target}<=view.lesson.lit
        for mode in ("2D","3D"):
            view.set_mode(mode)
            view.inspector.select(view.details.master)
            view.reset_camera()
            root.update()
            cap.capture(root,HERE/"graphs"/f"call-{sid}-{mode}.png",min_colors=8)
        checked.append(dict(id=sid,role_values=field["roles"],
                            pathway=view.projection.nodes[target].title,
                            binding=view.projection.nodes[origin].title))
    return checked


if __name__=="__main__":
    final=len(sys.argv)>1
    with tempfile.TemporaryDirectory() as tmp:
        original=sys.argv[1] if final else read(HERE.parent/"ports/nominate-two.json")["store"]
        source=Path(tmp)/"pathways"
        shutil.copytree(original,source)
        root=tk.Tk()
        root.geometry("1280x825")
        if final:
            cases=[("relative-targets.coached.json","F187")]
        else:
            cases=[("integers-targets.coached.json","F145"),("relative-targets.after.json","S187")]
        try:
            evidence=check(root,source,cases)
            label="price-verified.json" if final else "calls-verified.json"
            (HERE/"graphs"/label).write_text(json.dumps(evidence,indent=2)+"\n")
            print(evidence)
        finally:
            root.destroy()
