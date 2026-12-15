"""Build or verify the layer-visits diagram against the installed Inkling GGUF."""
import argparse
from itertools import groupby
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from moc_model_layers import load_layer_map

MODEL_ROUTES = ["control", "hybrid", "defer"]


def make_scene(layer_map):
    visits = layer_map["visits"]
    rows = [list(items) for _, items in groupby(visits, key=lambda visit: visit["pass_name"])]
    step, box_w, box_h, row_h = 91, 80, 48, 96
    width = 38 + step * max(map(len, rows))
    scene = dict(id="schedule", title="Every visit through the transformer",
                 subtitle=(f'{len(visits)} visits to {layer_map["physical_blocks"]} physical blocks per position. '
                           'Read each row left to right. Full and Window are causal attention modes. Select a visit for its range and state slot.'),
                 width=width, height=8 + row_h * len(rows), lanes=[], nodes=[], edges=[])
    for row, group in enumerate(rows):
        top = 7 + row_h * row
        phase = group[0]["pass_name"]
        first, last = group[0]["visit"], group[-1]["visit"]
        basis = {
            "Prelude": "From token embeddings",
            "Core pass 1": "From the prelude",
            "Final": "From the final core pass to the output head",
        }.get(phase, "Restart from the prelude with signals from the preceding core pass")
        scene["lanes"].append(dict(x=4, y=top, w=width-8, h=row_h-9,
                                   color="#eaf2f9", label=f"{phase}   ·   visits {first}–{last}   ·   {basis}"))
        for col, visit in enumerate(group):
            block, seq, slot = visit["block"], visit["visit"], visit["cache_slot"]
            x, y = 22 + col * step, top + 30
            full = visit["attention"] == "Full attention"
            attention = ("Full causal attention over the available prefix." if full else
                         f'{visit["attention"]} causal attention over recent positions.')
            label = f'Block {block}\n' + ("Full" if full else "Window")
            detail = (f'Visit {seq} of {len(visits)} · {phase}. Physical block {block} uses sequence-state slot {slot}. '
                      f'{attention} {visit["heads"]} query heads, {visit["kv_heads"]} key/value heads. '
                      f'The MoE selects {visit["selected_experts"]} of {visit["expert_count"]} experts per position. '
                      'Keys, values and short-convolution history belong to the current sequence and visit. ')
            if phase.startswith("Core"):
                detail += ('All core passes use the same physical block weights. Later passes start from the '
                           'prelude output and receive learned signals derived from the preceding pass.')
            scene["nodes"].append(dict(id=f"visit_{seq}", x=x, y=y, w=box_w, h=box_h, label=label,
                                       kind="engine", detail=detail.rstrip(), routes=MODEL_ROUTES, drill="layer"))
            if col:
                scene["edges"].append({"from": f"visit_{seq-1}", "to": f"visit_{seq}",
                                       "points": [[x-step+box_w, y+box_h//2], [x, y+box_h//2]],
                                       "routes": MODEL_ROUTES})
    return scene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the derived scene to this JSON file")
    options = parser.parse_args()
    scene = make_scene(load_layer_map())
    if options.output:
        options.output.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n")
        return
    atlas = json.loads((HERE / "atlas.json").read_text())
    stored = next((item for item in atlas["scenes"] if item["id"] == "schedule"), None)
    if stored != scene:
        raise SystemExit("The layer-visits diagram differs from the local checkpoint schedule.")
    print(f'Verified {len(scene["nodes"])} visits from the local GGUF header and pinned model schedule.')


if __name__ == "__main__":
    main()
