"""Decode the three durable components, compare graph identities and read the completed app trace."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from moc_admission import ram_admission_store
from moc_goods_apps import context, identifier
from moc_memory import Projection
from moc_memory_live import MemoryLesson
from moc_scene_memory import from_store_row
from moc_spatial_layout import layout

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("store", type=Path)
parser.add_argument("request", type=Path)
parser.add_argument("out", type=Path)
args = parser.parse_args()
store = ram_admission_store(args.store)
domains = ("math", "economics", "python")
files = [(store.path / (identifier(k) + ".apm")) for k in domains]
before = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
rows, _ = store.snapshot(include_evidence=False)
records = [from_store_row(store, row) for row in rows if row["contract"] in [context(k) for k in domains]]
assert len(records) == 3
g = Projection(records)
world = layout(g)
assert set(g.nodes) == set(world)
facts = []
for rec in g.records:
    view = rec.decoded
    assert view and "error" not in view
    assert len(rec.program) == 2
    assert all(not any(part in n.title for part in rec.program) for n in g.nodes.values())
    facts.append(dict(domain=rec.contract["domain"], title=rec.title, encoded_instruction_bytes=view["code_bytes"],
                      fields=rec.program, decoded_nodes=view["nodes"], decoded_edges=view["edges"],
                      decoded_output_expressions=view["output_expressions"]))
trace = json.loads(args.request.read_bytes())
lesson = SimpleNamespace(view=SimpleNamespace(full_projection=g), component_links={}, lit=set())
MemoryLesson.record_goods_build(lesson, trace)
assert lesson.lit == {r.key for r in records}
after = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
assert before == after
args.out.write_text(json.dumps(dict(records=facts, source_request=trace["id"],
                                    components_in_build=sorted(lesson.lit), wires=lesson.component_links,
                                    unchanged_checkpoint_hashes=after), indent=2, ensure_ascii=False) + "\n")
