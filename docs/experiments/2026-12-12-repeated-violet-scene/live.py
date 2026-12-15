"""Run a new first encounter and a repeat against the six original competing scenes."""
from pathlib import Path
import json
import shutil
import sys

from verify import HERE, FILES, RECEIPTS, ram_admission_store, records, run_scene
from moc_context_links import contract_id
from scene_pathways import FOLDER


def main():
    working = Path(sys.argv[1])
    working.mkdir(parents=True, exist_ok=False)
    source = ram_admission_store(Path.home()/".local/state/anpm/pathways")
    store_path = working/"checkpoints"
    (store_path/FOLDER).mkdir(parents=True)
    masks = {case["graph_id"] for case in json.loads((HERE/"recovered/summary.json").read_text())["cases"]}
    for key, ctx, _, _ in records(source):
        if key not in masks:
            operand = Path(FOLDER)/(key+".bin")
            marker = Path(contract_id(ctx)+".apm")
            for file in (operand, marker):
                shutil.copyfile(source.path/file,store_path/file)
    assets = FILES/RECEIPTS[2]/"assets"
    prompt = (assets/"prompt.txt").read_text()
    def count():
        return sum(1 for _ in records(ram_admission_store(store_path)))
    result = {"initial_graphs": count()}
    assert result["initial_graphs"] == 6
    for label, route in (("first","inkling"),("second","moc")):
        target = working/label
        receipt = run_scene(prompt,"anpm-enabled",target,1024,768,"software",store_path,1728)
        assert receipt["engine_route"] == route, receipt
        if label == "first":
            assert json.loads((target/"learning.json").read_text())["decision"] == "admitted"
        result[label] = {"route":route, "graph_count": count(), "prompt":receipt["prompt_positions"],
                         "decode": receipt["decode_positions"], "generation_ms": receipt["wall_ms"],
                         "render_ms": json.loads((target/"renderer.json").read_text())["sandbox"]["wall_ms"]}
    assert result["first"]["graph_count"] == result["second"]["graph_count"] == 7
    assert (working/"first/scene.png").read_bytes() == (working/"second/scene.png").read_bytes()
    result["identical_png"] = True
    (working/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)

if __name__ == "__main__":
    main()
