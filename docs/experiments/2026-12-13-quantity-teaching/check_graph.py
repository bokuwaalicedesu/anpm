"""Offline verification of the actual teacher graph across packed and sleep readers."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from moc_context_links import contract_id
from moc_graph_codec import pack_graph
from moc_memory import Projection, Record
from moc_packed_index import PackedIndex
from moc_part_quantity import PART_QUANTITY_CONTRACT, bind
from moc_part_quantity_teaching import _visible_claim, evaluate, _oracle
from moc_ram import RamAdmissions
from moc_sleep import candidates, discover, load_roots, pack
from moc_sleep_direct import DirectImage


def main():
    lesson = json.loads((HERE / "candidate-lesson.json").read_bytes())
    ctx = PART_QUANTITY_CONTRACT
    source = lesson["reviewed"][0]
    frame = bind(source["prompt"])
    _visible_claim(source["teacher_answer"], frame.unit, _oracle(frame), full_count=frame.whole / frame.per_unit)
    store = RamAdmissions(Path(lesson["store"]))
    direct = store.lookup_execution(ctx)
    expected = direct["graph"]
    code, edges = pack_graph(expected, direct["program"])
    value, _ = evaluate(expected, frame)
    assert value == _oracle(frame)
    record = Record(ctx, direct["program"], {}, graph=expected)
    projection = Projection([record])
    assert sum(label.startswith("Operand ") for _, _, label in projection.edges) == len(edges)

    def check(reader):
        row = reader.lookup_execution(ctx)
        assert row["numeric_qualified"] and list(row["graph"]["nodes"]) == expected["nodes"]
        assert evaluate(row["graph"], frame)[0] == value

    index = PackedIndex(store)
    check(index)
    roots = load_roots(store.path)
    groups = discover(roots)
    checked = []
    for helpers, nested in candidates(groups):
        image = DirectImage(pack(roots, groups, helpers, nested)[0])
        try:
            check(image)
            for root in roots:
                projected = image.lookup_execution_id(root.key)
                indexed = index.lookup_execution_id(root.key.hex())
                assert projected["program"] == indexed["program"]
                if indexed.get("graph"):
                    assert list(projected["graph"]["nodes"]) == indexed["graph"]["nodes"]
        finally:
            image.close()
        checked.append({"helpers": helpers, "nested": nested})
    result = {"store": str(store.path), "checkpoint_records":len(roots),
              "verified_layouts":checked, "contract_id":contract_id(ctx),"program":direct["program"],
              "opcodes_hex":code.hex(), "edges_hex":edges.hex(), "graph_bytes":len(edges)+len(code),
              "projection_nodes":len(projection.nodes), "projection_edges":len(projection.edges),
              "source_result":str(value), "fresh_panel_used":False,
              "method":"Reopened actual candidate, verified the original visible count and every stored node in each generated layout against the C++ packed-index reader. All layouts execute the original quantity graph with exact rational inputs."}
    (HERE/"graph-readback.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    main()
