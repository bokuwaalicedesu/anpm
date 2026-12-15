"""Inspect three learned relationship checkpoints and the shared arithmetic target in each memory index."""
import json
from pathlib import Path
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/"scripts"))
from moc_context_links import contract_id
from moc_part_quantity import PART_QUANTITY_CONTRACT as numeric, bind, inspect_binding
from moc_part_quantity_teaching import evaluate
from moc_ram import RamAdmissions
from moc_packed_index import PackedIndex
from moc_sleep import load_roots, pack
from moc_sleep_direct import DirectImage

path=Path(sys.argv[1])
store=RamAdmissions(path)
sources=json.loads((here.parent/"acquisition/sources.json").read_bytes())
built=PackedIndex(store)
image=DirectImage(pack(load_roots(path), {})[0])
rows=[]
try:
    for item in sources:
        f=inspect_binding(item["prompt"])
        ctx=f.scope.contract()
        row=store.lookup(ctx)
        target=contract_id(numeric)
        assert row["provenance"]["target_contract"]==target
        answer={}
        for index in (store,built,image):
            name=type(index).__name__
            connected=bind(item["prompt"],index)
            graph=index.lookup_execution_id(target)
            assert connected and graph["numeric_qualified"]
            amount,_=evaluate(graph["graph"],connected)
            answer[name]=connected.format_answer(amount)
        assert len(set(answer.values()))==1
        rows.append(dict(id=item['id'],scope=ctx,scope_key=contract_id(ctx),scope_program=row['program'],
                         target_contract=target,teacher_id=row['provenance']['teacher_request_id'],answer=answer))
finally:
    image.close()
(here/"graph-targets.json").write_text(json.dumps(rows, indent=2)+"\n")
for row in rows: print(row['id'],row['answer'],row['target_contract'][:12])
