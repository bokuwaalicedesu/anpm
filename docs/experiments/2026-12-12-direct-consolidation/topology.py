"""Read the physical root and helper calls of each packed candidate for the native viewer."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2] / "scripts"))
from moc_graph_codec import NAMES
from moc_sleep import HEADER, ENTRY, candidates, discover, load_roots, pack
from moc_ram_guard import guarded_training

def operations(data, helper_names):
    return [{"helper":helper_names[op & 63],"parameter":bool(op & 64)} if op & 128 else
            {"op":NAMES[op]} for op in data]

def inspect(store):
    with guarded_training() as guard:
        roots=load_roots(store,guard.check)
        groups=discover(roots,guard.check)
        participants={r.key for _, sites in groups.values() for r,_,_ in sites}
        roots_by_key={r.key:r for r in roots}
        result={}
        for names,nested in candidates(groups):
            blob,charges=pack(roots,groups,names,nested)
            order=sorted(names,key=lambda name:(len(groups[name][0]),name))
            count,helper_size=HEADER.unpack_from(blob)
            start=HEADER.size+ENTRY.size*count
            offset=start
            helpers=[]
            for name in order:
                n,m=blob[offset:offset+2]
                helpers.append(dict(name=name,operations=operations(blob[offset+2:offset+2+n],order),
                                    bytes=2+n+m))
                offset+=2+n+m
            assert offset==start+helper_size
            callers=[]
            for i in range(count):
                key,relative,flags=ENTRY.unpack_from(blob,HEADER.size+i*ENTRY.size)
                if key not in participants:continue
                root=roots_by_key[key]
                at=offset+relative
                ops=operations(blob[at+2:at+(flags>>1)],order)
                callers.append(dict(contract=key.hex(),root=root.contract["operation"],domain=root.contract["domain"],
                                    logical_nodes=len(root.pattern),operations=ops))
            callers.sort(key=lambda c:(c["domain"],c["root"]))
            assert sum("helper" in op for c in callers+helpers for op in c["operations"])==charges["helper_reference_opcodes"]
            key=sha256(blob).hexdigest()
            result[key]=dict(names=order,nested=nested,bytes=len(blob),charges=charges,helpers=helpers,callers=callers)
        return result

if __name__=="__main__":
    p=ArgumentParser();p.add_argument("--store",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    args.output.write_text(json.dumps(inspect(args.store),indent=2)+"\n")
