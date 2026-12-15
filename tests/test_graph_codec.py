"""Check the binary ABI, old-file recovery, and the exact bytes exposed in the inspector."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_graph_codec import EXPRESSION, GROUNDED, node_encoding, pack_graph, unpack_graph
from moc_ram import HDR, MAGIC, OLD_MAGIC, RamAdmissions, encode


class CompactGraphTests(unittest.TestCase):
    def test_reads_legacy_file_without_rewriting_or_relearning(self):
        contract = {"domain": "percentage_change", "operation": "amount_lost"}
        graph = {"schema": EXPRESSION, "output": 2, "nodes": [
            {"op":"base","inputs":[]}, {"op":"rate","inputs":[]}, {"op":"multiply","inputs":[0,1]}]}
        program = [n["op"] for n in graph["nodes"]]
        ev = {"teacher_request_id": "a" * 100}
        parts = [encode(contract), b"", encode(ev), bytes.fromhex("02000000 000106"),
                 bytes.fromhex("00000000 01000000")]
        body = HDR.pack(OLD_MAGIC, *map(len, parts)) + b"".join(parts)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / (hashlib.sha256(parts[0]).hexdigest()+".apm")
            before = body + hashlib.sha256(body).digest()
            path.write_bytes(before)
            store = RamAdmissions(directory)
            self.assertEqual(store.lookup(contract), {"graph":graph, "program":program, "provenance":ev})
            self.assertEqual(store.admit(contract, program, {}, graph=graph), ev)
            self.assertEqual(path.read_bytes(), before)

    def test_grounded_registry_and_storage_use_typed_operands(self):
        graph = {"schema":GROUNDED, "output":3, "nodes":[
            {"op":"source_celsius","inputs":[]},{"op":"scale_nine_fifths","inputs":[0]},
            {"op":"plus_32","inputs":[1]},{"op":"worked_conversion","inputs":[0,2]}]}
        program = [n["op"] for n in graph["nodes"]]
        codes, wires = pack_graph(graph,program)
        self.assertEqual((len(codes),wires), (6, bytes([0,1,0,2])))
        self.assertEqual(unpack_graph(codes,wires),graph)
        self.assertEqual(node_encoding(graph,3)["edge_bytes_hex"],"00 02")
        bad = json.loads(json.dumps(graph))
        bad["nodes"][-1]["inputs"].reverse()
        with self.assertRaises(ValueError):
            pack_graph(bad,program)
        with self.assertRaises(ValueError):
            unpack_graph(codes,wires+b"\x00")
        with tempfile.TemporaryDirectory() as d:
            store=RamAdmissions(d)
            context={"domain":"temperature", "operation":"work"}
            store.admit(context,program,{"teacher":"a"*350},graph=graph)
            checkpoint, = Path(d).glob("*.apm")
            self.assertEqual(checkpoint.read_bytes()[:8],MAGIC)
            self.assertEqual(RamAdmissions(d).lookup(context)["graph"],graph)

    def test_wide_indices_and_graph_size_boundary(self):
        for count,width in [(256,1),(257,2)]:
            nodes=[{"op":"base","inputs":[]} for _ in range(count-1)]
            nodes.append({"op":"add","inputs":[0,count-2]})
            graph={"schema":EXPRESSION,"nodes":nodes,"output":count-1}
            codes,edges=pack_graph(graph,[n["op"] for n in nodes])
            self.assertEqual((codes[0],len(edges)),(width,2*width))
            self.assertEqual(unpack_graph(codes,edges),graph)
