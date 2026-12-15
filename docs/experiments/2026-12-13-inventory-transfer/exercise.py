"""Isolated real teacher acquisition, public-route transfer tests and prior-version ablation."""
import argparse
from hashlib import sha256
import gzip
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc
import moc_client


def snapshot(store):
    rows, _ = store.snapshot(include_evidence=True)
    return [{"contract":r["contract"],"program":r.get("program"),"graph":r.get("graph"),"key":r.get("key")} for r in rows]


def summary(row):
    data={k:row.get(k) for k in ("id","route","reason","variant","answer","elapsed_ms","ordinary_wall_ms","qualification",
                                 "admission","prompt_rows","decode_rows","execution_route","foreground_teacher_calls")}
    data["request_id"] = data.pop("id")
    native = row.get("native") or {}
    data["native"] = {k:native[k] for k in ("id","answer","elapsed_ms","finish_reason","prompt_rows","decode_rows","engine_timings") if k in native}
    data["node_operations"] = [s.get("details",{}) for s in row["stages"] if s["name"].startswith("node_count_")]
    data["probes"] = [s for s in row["stages"] if s["name"]=="count_probe"]
    return data


def request(prompt,store,live):
    calls=[]
    control=moc_client.native_control
    def observe(query,*args,**kwargs):
        call={"prompt":query}
        calls.append(call)
        if not live:
            raise RuntimeError("Instrumented native boundary for evaluation")
        native=control(query,*args,**kwargs)
        call.update({k:native.get(k) for k in ("id","route","answer","finish_reason","prompt_rows","decode_rows","elapsed_ms")})
        return native
    with patch("moc_client.native_control", side_effect=observe):
        result = ask_moc(prompt,admissions_path=store,grounded=True,save=False)
    return dict(prompt=prompt,**summary(result),attempts=calls)


def main():
    args=argparse.ArgumentParser()
    args.add_argument("phase",choices=("train","frozen","prior-frozen"))
    args.add_argument("--store",type=Path,required=True)
    args.add_argument("--out",type=Path,required=True)
    cfg=args.parse_args()
    if cfg.out.exists():
        raise SystemExit("Use fresh output name")
    panel=json.loads((HERE/"panel.json").read_text())
    panel_sha=sha256((HERE/"panel.json").read_bytes()).hexdigest()
    os.environ["ANPM_ROUTER_TEACHING"]="off" # Keep offline nominations separate from pathway acquisition in this study.
    with tempfile.TemporaryDirectory() as tmp:
        if cfg.phase=="prior-frozen":
            module=Path(tmp)/"moc_count_lesson.py"
            module.write_bytes(gzip.decompress((HERE/"pre-transfer.py.gz").read_bytes()))
            spec=importlib.util.spec_from_file_location("moc_count_lesson",module)
            old=importlib.util.module_from_spec(spec)
            sys.modules[spec.name]=old
            spec.loader.exec_module(old)
        import moc_count_lesson
        store=ram_admission_store(cfg.store)
        initial=snapshot(store)
        data={"phase":cfg.phase,"panel_sha256":panel_sha,
              "binder_sha256":sha256(Path(moc_count_lesson.__file__).read_bytes()).hexdigest(),
              "initial":initial,"store":str(store.path),"rows":[]}
        if cfg.phase=="train" and initial:
            raise SystemExit("Training starts only in a fresh isolated store")
        groups=("teaching",) if cfg.phase=="train" else ("teaching","positive","negative")
        for group in groups:
            for case,prompt,*expected in panel[group]:
                before=len(snapshot(store))
                got=request(prompt,store,cfg.phase=="train")
                ans=got["answer"] or ""
                if expected and cfg.phase!="train":
                    n=expected[0]
                    full=re.fullmatch(rf"(?:you (?:now )?have )?{n} {'apple' if n==1 else 'apples'}(?: (?:left|now|remaining))?[.!]?",ans.strip(),re.I)
                    correct=(full is not None and got['route']=='moc' and not got['attempts']
                        and got['prompt_rows']==got['decode_rows']==0)
                elif not expected:
                    correct=bool(got['attempts']) and got['route']!='moc'
                else:
                    correct=got['admission'].get('decision')=='admitted' and len(got['attempts'])==3
                row=dict(id=case,group=group,expected=expected[0] if expected else "teacher boundary",
                         correct=correct,initial_graphs=before,final_graphs=len(snapshot(store)),**got)
                data["rows"].append(row)
                data["final"]=snapshot(store)
                cfg.out.write_text(json.dumps(data,indent=2)+"\n")
                print(case,row["route"],repr(row["answer"]),row["correct"],len(got["attempts"]),flush=True)

if __name__=="__main__":
    main()
