"""One teacher-authored resubmission using the actual qualification failure as feedback."""
from hashlib import sha256
import json
import shutil
from time import perf_counter
from pilot import HERE, PROTOCOL, STORE, TEXT, api, ask, save, serving, shape

plan = HERE / "repair-protocol.json"
if sha256(plan.read_bytes()).hexdigest() != (HERE / "repair-protocol.sha256").read_text().split()[0]:
    raise ValueError("Changed prospective repair policy")
old = json.loads((HERE/"acquisition.json").read_bytes())
if old["result"]["status"] != "withheld":
    raise ValueError("This registered arm requires a genuine withheld source")
schema = shape(source_lesson=TEXT, novel_family_a=TEXT, contrast_a=TEXT, novel_family_b=TEXT, contrast_b=TEXT)
question = ("The existing ANPM verifier returned this reason: " + old["result"]["reason"] +
    ". Repair this lesson as a curriculum teacher. Preserve the meaning and both names; state every quantity with its owner. "
    "In grammatical naming clauses use indefinite articles and ordinary words; use numeric words only for the two physical counts. "
    "The frozen source facts: " + PROTOCOL["source_facts"] + " The previously rejected lesson was: " + old["proposed_source"] +
    " Separately, propose two distinct unit-pricing families that require different computations from this quantity conversion. "
    "For each give a minimal contrast to distinguish it; prefer one about dividing to recover a unit price, one about comparing alternatives.")
reply = ask("repair-proposal", question, schema)
new_store = HERE / "repair-store"
shutil.copytree(STORE,new_store)
key = "inkling-topic-kelvo-source-repair"
start = perf_counter()
with serving(new_store,True) as base:
    result = api(base, "/discover", dict(lesson_id=key,lesson=reply["source_lesson"]))
    assert api(base,"/lessons/"+key)==result
save(HERE/"repair-acquisition.json",dict(proposed_source=reply["source_lesson"],result=result,wall_ms=(perf_counter()-start)*1000))
print(result['status'],result.get('source_check',result.get('reason')))
