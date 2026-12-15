"""Teach one ordinary desktop request, then reopen the persisted graph in a separate interpreter."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_capacity_wording import candidate
from moc_client import ask_moc


def write(path, obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False))


def snapshot(store):
    return {f.name:sha256(f.read_bytes()).hexdigest() for f in sorted(store.glob("*.apm"))}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=("teach","reopen"))
    ap.add_argument("output",type=Path)
    ap.add_argument("--store",type=Path,default=Path.home()/".local/state/anpm/pathways")
    args=ap.parse_args()
    root=Path(__file__).parent
    seed=json.loads((root/"role-panel.json").read_bytes())["teaching"]
    wording=candidate(seed)
    path=args.output
    if args.action=="teach":
        path.mkdir(parents=True,exist_ok=False)
        store=ram_admission_store(args.store)
        before=snapshot(args.store)
        existing=store.lookup_execution(wording.contract)
        write(path/"before.json",dict(original=before,wording=existing,base=wording.bound(True).contract_id))
        if not existing:
            row=ask_moc(seed,admissions_path=store,grounded=True,save=True,general_max_tokens=1400)
            write(path/"ordinary.json",row)
            print(row.get("admission"),flush=True)
            assert row["admission"]["decision"]=="admitted" and row["admission"]["program"]==["demand_first"]
        else:
            print("Existing durable role binding",existing,flush=True)
    else:
        before=json.loads((path/"before.json").read_bytes())["original"]
        store=ram_admission_store(args.store)
        q=seed.replace("22 GB","9 GB").replace("10 GB","27 GB")
        with patch("moc_client.native_control",side_effect=AssertionError("Teacher was invoked")):
            row=ask_moc(q,admissions_path=store,grounded=True,save=True)
        write(path/"reopened.json",row)
        assert row["route"]=="moc" and row["capacity_comparison"]["result"]=="SPARE"
        assert row["capacity_comparison"]["gap"]=="18 GB" and row["capacity_wording"]["program"]==["demand_first"]
        assert row["prompt_rows"]==row["decode_rows"]==0 and not row["foreground_teacher_calls"]
        after=snapshot(args.store)
        changed={k:after.get(k) for k,v in before.items() if after.get(k)!=v}
        added=sorted(after.keys()-before.keys())
        write(path/"recovery.json",dict(route=row["route"],program=row["capacity_wording"]["program"],gap="18 GB",
            measured_ms=row["elapsed_ms"],teacher_positions=0,baseline_count=len(before),after_count=len(after),
            changes_to_preexisting=changed,new_checkpoint_ids=added,origin=wording.shape))
        assert not changed,changed
        print(row["answer"],row["elapsed_ms"],"ms; prior files unchanged",len(before),"new",added,flush=True)


if __name__=="__main__":
    main()
