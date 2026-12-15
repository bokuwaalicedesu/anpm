"""Compare executable graph bytes for exactly the same validated nodes, inputs and output."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from moc_graph_codec import EXPRESSION, layout, pack_graph
from moc_ram import RamAdmissions, encode, unpack_graph


def compare(snapshot):
    rows = []
    with TemporaryDirectory() as d:
        store = RamAdmissions(d)
        empty = store.measure()
        for item in snapshot["rows"]:
            graph = item["graph"]
            codes, edges = pack_graph(graph, item["program"])
            assert unpack_graph(codes, edges) == graph
            width, nodes, operands = layout(codes, edges)
            contract = item["contract"]
            store.admit(contract, item["program"], item["provenance"], graph=graph)
            rows.append({"domain":contract["domain"], "operation":contract["operation"], "nodes":nodes,
                         "operand_edges":operands, "operand_width":width, "header_bytes":1+width,
                         "opcode_bytes":nodes, "edge_bytes":len(edges), "binary_bytes":len(codes)+len(edges),
                         "compact_json_bytes":len(encode(graph)),
                         "v1_graph_bytes":(4+nodes+4*operands) if graph["schema"] == EXPRESSION else None})
        final = store.measure()
        assert RamAdmissions(d).records() == store.records()
    totals = {field:sum(row[field] for row in rows) for field in
              ("nodes","operand_edges","header_bytes","opcode_bytes","edge_bytes","binary_bytes","compact_json_bytes")}
    return {"definition":"Executable graph bytes include schema/width, output id, opcodes and ordered operands. "
            "JSON comparison serializes exactly the same graph without whitespace. Checkpoints and RAM also include "
            "contract, validation evidence and their respective overhead.", "rows":rows, "totals":totals,
            "initial_store_bytes":empty["resident_bytes"],"final_store_bytes":final["resident_bytes"],
            "checkpoint_bytes":final["checkpoint_bytes"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("snapshot",type=Path)
    ap.add_argument("--output",type=Path)
    args = ap.parse_args()
    data = compare(json.loads(args.snapshot.read_bytes()))
    rendered = json.dumps(data,indent=2)+"\n"
    if args.output:
        with args.output.open("x") as out:
            out.write(rendered)
    print(rendered)
