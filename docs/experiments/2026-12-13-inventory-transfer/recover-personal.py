"""Verify the user's original saved run, qualify it, then try the normal desktop request path."""
from pathlib import Path
import json
import runpy
import sys
HERE=Path(__file__).resolve().parent
SCRIPTS=HERE.parents[2]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from moc_admission import admission_store
from moc_client import ask_moc, clock_value, history_file, native_control
from moc_count_lesson import admit_observation
from moc_context_links import contract_id

SOURCE_ID="4d7793b3a8e34f708fdde9636ef5e387"
def main():
    source=runpy.run_path(str(SCRIPTS/"backfill-explanation.py"))["load_observations"]
    question,native=source(history_file(),[SOURCE_ID])[SOURCE_ID]
    store=admission_store()
    original_native="442d32e2d38d4a7cb938aed5998fc806"
    assert native["id"]==original_native and native["finish_reason"]=="eos"
    def probe(changed):
        return native_control(changed,clock_value(None),general_text=True,max_tokens=1024)
    evidence=admit_observation(store,question,native,probe)
    runs=[]
    for q,want in [(question,"5 apples now."),("I have 9 apples and get 4 apples from Alice. How many apples do I have now?","13 apples now.")]:
        run=ask_moc(q,grounded=True,admissions_path=store,save=False)
        assert run["route"]=="moc" and run["answer"]==want and run["prompt_rows"]==run["decode_rows"]==0
        runs.append({k:run.get(k) for k in ("prompt","bindings","route","answer","elapsed_ms","prompt_rows","decode_rows","program")})
    data=dict(source_desktop_id=SOURCE_ID,source_teacher_id=original_native,context_id=contract_id(evidence["context"]),
              archived_question_resubmissions=0,admission=evidence,repeats=runs)
    out=HERE/"personal-recovery.json"
    if not out.exists():
        out.write_text(json.dumps(data,indent=2)+"\n")
    print([(row["answer"],row["elapsed_ms"]) for row in runs])
if __name__=="__main__":main()
