"""Show the normal worker's learned clause combinations as their own desktop study."""
from collections import Counter
from pathlib import Path
import json

from publish import role_inputs,write
HERE=Path(__file__).resolve().parent
FOLDER=HERE.parent/"clause-composition"
def read(name):return json.loads((FOLDER/name).read_bytes())
def main():
    before,after,worker=[read(n) for n in ("worker-offline-before.json","worker-offline.json","worker.json")]
    if (FOLDER/"worker-offline-post-veto.json").is_file():
        after=read("worker-offline-post-veto.json")
    if before["panel_sha256"]!=after["panel_sha256"] or before["socket_attempts"] or after["socket_attempts"]:
        raise ValueError("Different panels or teacher contacts")
    groups={"first changed clause":"One rewritten clause","second changed clause":"One rewritten clause",
        "both changed at once":"Two rewritten clauses together","both with exchanged dimensions":"Two rewritten clauses together"}
    pairs=[];cases=[];tally=Counter()
    for b,a in zip(before["rows"],after["rows"],strict=True):
        scenario=a["case"];desired=scenario["criterion"]
        assert b["case"]==scenario
        key=scenario["ordinal"];group=groups.get(key,"Boundary controls")
        def render(row):
            local=row["status"]=="local"
            x,y=role_inputs(row)
            success=(row["answer"]==desired and type(x)==type(y)==int and x**y==int(desired) and
                      row["prompt_rows"]==row["decode_rows"]==0) if local and desired!="defer" else row["status"]=="deferred" and desired=="defer"
            grade=("Correct count" if local else "Correct deferral") if success else ("Unexpected answer" if local else "Needs Inkling")
            return dict(route="ANPM only" if local else "Offline deferral",grade=grade,elapsed_ms=row["ms"],positions=0,
                answer=row["answer"] or "Inkling was disconnected.",reason=row["reason"])
        new,old=render(a),render(b)
        good=new["grade"].startswith("Correct")
        if good:tally[group]+=1
        pairs.append(dict(id=key,name=key.capitalize(),prompt=scenario["prompt"],baseline=old,candidate=new))
        cases.append(dict(name=key.capitalize(),group=group,expected=desired,predicted=new["route"],correct=good,outcome=new["grade"],
             details=dict(prompt=scenario["prompt"],calculation_inputs=role_inputs(a),before_answer=old["answer"],after_answer=new["answer"],
                    original_teacher_request=worker["teacher_id"],underlying_rule=worker["clause_contract_id"],graph_events=a["stages"])))
    assert sum(tally.values())==len(pairs)
    source=FOLDER.parents[1]/"2026-12-13-phase3-next-eight/prospective/batch/row-75.json"
    initial=json.loads(source.read_bytes());assert initial["native_request"]==worker["teacher_id"]
    metrics=[dict(label="One rewritten clause",value=f'{tally["One rewritten clause"]}/2',scope="Replace each teacher-qualified clause alone."),
             dict(label="Two rewritten clauses together",value=f'{tally["Two rewritten clauses together"]}/2',scope="Apply both independently qualified changes, including a second question with the operands exchanged."),
             dict(label="Outside the qualified composition",value=f'{tally["Boundary controls"]}/5 deferred',scope="Rules for occupancy, order, reuse and requested output must still hold."),
             dict(label="Original Inkling fallback",value=f'{initial["answer_ms"]/1000:.3f} s',scope="The initial public teaching example. This time is for the original source question, not the later wording or numerical variants."),
             dict(label="Clause representation",value=f'{worker["clause_program_bytes"]} B',scope="The worker's encoded clause-family program. Separate from the numerical graph and teacher evidence."),
             dict(label="Background review",value=f'{worker["updated_at"]-worker["created_at"]:.2f} s',scope="Time from review enqueue to durable decision, including scheduling.")]
    purpose="Can two clauses Inkling taught separately appear together in a new counting request?"
    manifest=dict(schema="anpm.desktop-study.v1",iteration="choice-role-teaching",title="Combining two clauses taught by Inkling",description=purpose,
       overview=dict(purpose=purpose,architecture="ANPM binds the alternative count and slot count, matches a verified option for each clause, and sends the operands to its stored counting graph.",
           baseline="Use the 67-record checkpoint from before the clause family was admitted. Inkling is disconnected.",
           candidate="Use the growing store with the clause family qualified by the normal background worker. The same questions run in another disconnected process.",
           method="Inkling proposed a new way to express the two clauses separately. Each qualified with its own counterexamples and changed numbers. The test first substituted them individually, then used both in the same question.",
           result="Both single-clause variants and both previously untested combinations ran locally. All five boundary cases deferred.",
           limits="These are recombinations within one verified clause family. General language transfer uses the separately sealed prompts in the main experiment. Each timing is a single request."),
       arm_names=["Before clause admission · offline","After clause admission · offline"],cases=cases,pairs=pairs,metrics=metrics,
       method=[dict(label="Timing boundary",value="The paired table times full routing and local execution or disconnected deferral. Initial requests in each arm also incur lazy initialization."),
               dict(label="Correctness",value="Local numerical answers must match independent arithmetic; the negative requests must defer. Neither arm contacted Inkling.")],
       sources=["protocol.md","worker.json","worker-panel.json","worker-offline-before.json","worker-offline.json","worker-ram.json","make_worker_panel.py"])
    if (FOLDER/"worker-offline-post-veto.json").exists():manifest["sources"].append("worker-offline-post-veto.json")
    write(FOLDER/"desktop-study.json",manifest)
    print(tally)
if __name__=="__main__":main()
