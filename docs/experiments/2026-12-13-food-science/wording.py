from argparse import ArgumentParser
from pathlib import Path
import json
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_food_wording import status
root=Path(__file__).resolve().parent
ap=ArgumentParser()
ap.add_argument("phase",choices=["learn","probe"])
ap.add_argument("output",type=Path)
ap.add_argument("--personal",action="store_true")
ap.add_argument("--only",choices=["DIGESTION","BONE"])
args=ap.parse_args()
args.output.mkdir(parents=True,exist_ok=True)
store=ram_admission_store() if args.personal else ram_admission_store(root/"checked/store")
panel=json.loads((root/"wording-panel.json").read_bytes())
rows=[]
class Denied(BaseException): pass
fresh_foods=json.loads((root/"unused-foods.json").read_bytes())
training_prompts = panel["development"] if not args.only else [panel["development"][("DIGESTION","BONE").index(args.only)]]
for prompt in training_prompts if args.phase=="learn" else panel["changed_food"]+fresh_foods+panel["controls"]:
    try:
        if args.phase=="probe":
            with patch("moc_client.native_control",side_effect=Denied()):
                run=ask_moc(prompt,admissions_path=store,save=False,grounded=True)
        else:
            run=ask_moc(prompt,admissions_path=store,save=False,grounded=True,general_max_tokens=1200)
        row={k:run.get(k) for k in ("route","prompt","answer","id","prompt_rows","decode_rows","elapsed_ms","admission","food_wording","food_science")}
    except Denied:
        row=dict(prompt=prompt,route="teacher required")
    rows.append(row)
    (args.output/(args.phase+".json")).write_text(json.dumps(rows,indent=2))
    print(prompt,row["route"],(row.get("admission") or {}).get("decision"),flush=True)
if args.phase=="learn":
    print({k:status(store,k) for k in ("DIGESTION","BONE")})
    assert all(status(store,k)['scope']=="promoted" for k in ((args.only,) if args.only else ("DIGESTION","BONE")))
else:
    assert all(r['route']=='moc' for r in rows[:4])
    assert all(r['route']=='teacher required' for r in rows[4:])
