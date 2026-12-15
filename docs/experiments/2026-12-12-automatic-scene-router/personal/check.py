"""Ordinary personal store; run once to teach, then in a fresh process on changed operands."""
import json
from pathlib import Path
import sys
from moc_admission import admission_store
from moc_client import ask_moc
from moc_router_cycle import status

mode = sys.argv[1]
assert mode in ("first","transfer")
prompt = {"first":"Quick question: what is 23 minus 5?", "transfer":"Quick question: what is 41 minus 13?"}[mode]
s = admission_store()
run = ask_moc(prompt,admissions_path=s,grounded=True,save=False,general_max_tokens=1024)
result = {k:run.get(k) for k in ("id","prompt","answer","route","prompt_rows","decode_rows","elapsed_ms","router_feedback","router_binding")}
result["router_generation"] = status(s)["generation"]
Path(__file__).with_name(mode+".json").write_text(json.dumps(result,indent=2)+"\n")
print(result)
