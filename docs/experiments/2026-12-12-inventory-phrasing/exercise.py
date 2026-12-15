"""Replay a frozen public-entry panel on a scratch clone of the personal store.

Misses use an instrumented teacher call; the separate live run uses ordinary
Inkling and a truly empty scratch store. Never writes personal learning state.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2] / "scripts"))
from moc_client import ask_moc
from moc_ram import RamAdmissions

PERSONAL = Path.home()/".local/state/anpm/pathways"
PANEL = HERE/"panel.json"

def compact(r):
    fields=("id","prompt","answer","route","route_kind","variant","skill","reason","admission",
            "prompt_rows","decode_rows","elapsed_ms","ordinary_wall_ms","qualification","program")
    row={k:r[k] for k in fields if k in r}
    native=r.get("native") or {}
    row["native"]={k:native[k] for k in ("id","answer","finish_reason","prompt_rows","decode_rows") if k in native}
    row["probes"]=[s for s in r.get("stages",[]) if s["name"]=="count_probe"]
    return row

def main():
    mode = sys.argv[1]
    filename=HERE/(mode+".json")
    if filename.exists():
        raise SystemExit("Use a new output name to preserve previous results")
    panel=json.loads(PANEL.read_text())
    collected=[]
    with TemporaryDirectory(prefix="inventory-phrasing-") as temp:
        path=Path(temp)/"store"
        live=mode.startswith("live")
        if not live: shutil.copytree(PERSONAL,path)
        else: path.mkdir()
        for name,prompt,wanted in (panel if not live else [panel[0],panel[0],panel[2],panel[3]]):
            calls=[]
            def recorded(question,*args,**kwargs):
                calls.append(question)
                raise RuntimeError("Instrumented teacher boundary")
            def run():
                return ask_moc(prompt, admissions_path=RamAdmissions(path), grounded=True, save=False)
            if live: result=run()
            else:
                with patch("moc_client.native_control",side_effect=recorded):
                    result=run()
            row=compact(result)
            row.update(case=name,expected= wanted,teacher_attempts=calls)
            row["correct"]= (result.get("route")=="moc" and result.get("answer")==wanted
                             if wanted is not None else bool(calls) and result.get("route")!="moc")
            collected.append(row)
        data={"panel_sha256":hashlib.sha256(PANEL.read_bytes()).hexdigest(),"mode":mode,
              "rows":collected}
        filename.write_text(json.dumps(data,indent=2)+"\n")
        for r in collected:
            print(r["case"], r.get("variant"), r["route"], r.get("answer"),r["correct"])
if __name__=="__main__": main()
