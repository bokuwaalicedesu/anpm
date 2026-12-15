"""Verify learned examples through the packed index and candidate sleep images."""
import argparse
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from inkling import save_report
from moc_context_links import contract_id
from moc_graph_codec import pack_graph
from moc_memory import Projection,Record
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions
from moc_sleep import candidates,discover,load_roots,pack
from moc_sleep_direct import DirectImage
import moc_linear_factor as factor
import moc_scalar_relation as scalar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path.home()/".local/state/anpm/pathways")
    parser.add_argument("--out", type=Path, default=HERE/"packed.json")
    parser.add_argument("--include-counting", action="store_true")
    args = parser.parse_args()
    root = args.store
    store=RamAdmissions(root)
    index=PackedIndex(store)
    cases=[(scalar,"If ‖q‖ = 3, find q · q.","9. (3 × 3) = 9.")]
    if (HERE/"factor/recovery.json").is_file() and store.lookup_execution(factor.CONTRACT):
        cases.append((factor,"Factor 28j - 42.","14(2j - 3)"))
    if args.include_counting:
        import moc_repeated_choices as choices
        cases.append((choices,
            "A code has 5 positions and 3 symbols. Symbols can repeat. Every position must be filled. How many codes are possible?",
            "243"))
    def check(reader):
        for module,prompt,answer in cases:
            run={}
            assert module.handle(prompt,reader,run,lambda *args:None,lambda *args,**kw:None)
            assert run["answer"]==answer
    check(index)
    roots=load_roots(root)
    groups=discover(roots)
    layouts=[]
    for helpers,nested in candidates(groups):
        image=DirectImage(pack(roots,groups,helpers,nested)[0])
        try:
            check(image)
            for saved in roots:
                row=index.lookup_execution_id(saved.key.hex())
                projected=image.lookup_execution_id(saved.key)
                assert row["program"]==projected["program"]
                if row.get("graph"):
                    assert list(projected["graph"]["nodes"])==row["graph"]["nodes"]
            layouts.append({"helpers":helpers,"nested":nested,"records":len(roots)})
        finally:
            image.close()
    records=[]
    for m,prompt,answer in cases:
        row=store.lookup_execution(m.CONTRACT)
        codes,edges=pack_graph(row["graph"],row["program"])
        projection=Projection([Record(m.CONTRACT,row["program"],{},graph=row["graph"])])
        assert sum(label.startswith("Operand ") for _,_,label in projection.edges)==len(edges)
        records.append({"contract":m.CONTRACT,"source":prompt,"value":answer,"nodes":len(row["graph"]["nodes"]),
                        "edges":len(edges),"graph_bytes":len(codes)+len(edges),
                        "checkpoint_bytes":(root/(contract_id(m.CONTRACT)+".apm")).stat().st_size})
    save_report(args.out,{"records":records,"layouts":layouts,"all_checkpoints":len(roots),
                "method":"C++ index and consolidated C++ image lookup, Python domain execution. Checked every persisted logical graph against the original index; no promotion or compaction."})
    print("records",len(roots),"layouts",len(layouts),"live contracts",len(cases))
if __name__=="__main__":
    main()
