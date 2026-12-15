"""Grade disconnected request receipts against a sealed oracle and publish paired desktop studies."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import os
import re

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
TITLE="Can Inkling teach which number is the choice and which is the position?"
HEADINGS={"Question moved and numbers changed":"Presentation test · question moved", "Coached source":"Known questions used for teaching", "Original controls":"Original boundary controls",
          "New quantities, coached wording":"Coached wording with different numbers",
          "Independent new wording":"Independent new questions", "Independent controls":"Independent new controls",
          "Reserve new wording":"Final sealed questions", "Reserve controls":"Final sealed controls"}

def read(path):
    return json.loads(path.read_bytes())

def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")

def role_inputs(trace):
    # Check operands from actually executed typed input nodes. A correct scalar
    # by coincidence cannot conceal swapped numerical roles.
    nodes={}
    for stage in trace.get("stages",[]):
        d=stage.get("details",{})
        if d.get("operation") in ("choices_per_position","ordered_position_count"):
            nodes[d["operation"]]=d.get("output_value")
    return nodes.get("choices_per_position"),nodes.get("ordered_position_count")

def grade(case,row):
    if row["status"]=="deferred":
        return "Correct deferral" if case["expected"] is None else "Needs Inkling"
    if row["status"]!="local":
        return "Execution error"
    t=row["trace"]
    if case["expected"] is None:
        return "Unexpected local acceptance"
    if t.get("foreground_teacher_calls") or t.get("prompt_rows")!=0 or t.get("decode_rows")!=0:
        return "Unexpected teacher work"
    if role_inputs(t) != (case["choices"],case["slots"]):
        return "Wrong or unobserved operand binding"
    answer=(t.get("answer") or "").strip()
    return "Correct count and roles" if re.fullmatch(r"\d+",answer) and int(answer)==case["expected"] else "Wrong answer"

def arm_view(case,row):
    trace=row["trace"]
    return dict(route="ANPM only" if row["status"]=="local" else "Offline deferral" if row["status"]=="deferred" else "Error",
                grade=grade(case,row),elapsed_ms=row["wall_ms"],positions=0,answer=trace.get("answer") or "Inkling was disconnected.",
                reason=trace.get("reason"),timing_scope="Single desktop request from routing to a local answer or a request for the disconnected teacher.")

def evaluate(folder):
    frozen=read(folder/"freeze.json")
    if sha256((folder/"panel.json").read_bytes()).hexdigest()!=frozen["panel_sha256"]:
        raise ValueError("Frozen questions have changed.")
    cases=read(folder/"panel.json")["rows"]
    arms={}
    for arm in ("before","code-only","after"):
        newest=folder/f"{arm}-veto.json"
        receipt=read(newest if arm!="before" and newest.exists() else folder/f"{arm}.json")
        if receipt["contacts"] or receipt["panel_sha256"]!=frozen["panel_sha256"] or receipt["network"]==receipt["parent_network"]:
            raise ValueError("Invalid scope or isolation for offline evaluation.")
        if [r["id"] for r in receipt["rows"]]!=[c["id"] for c in cases]:
            raise ValueError("Duplicate, missing or reordered case.")
        arms[arm]=receipt
    if arms["before"]["serving_image"]["digest"]!=arms["code-only"]["serving_image"]["digest"]:
        raise ValueError("The code-only arm must reopen the original store.")
    return cases,[dict(case=case,arms={arm:r["rows"][i] for arm,r in arms.items()}) for i,case in enumerate(cases)]

def main():
    rows=[]
    for folder in [HERE,HERE/"reserve",HERE/"presentation"]:
        if (folder/"after.json").exists():
            _,group=evaluate(folder)
            rows.extend(group)
    if not rows:
        raise ValueError("No scored arms available.")
    scores={};groups={};cases=[];pairs=[]
    for row in rows:
        c=row["case"];key=c["id"];arms=row["arms"];t=arms["after"]["trace"]
        v={k:arm_view(c,a) for k,a in arms.items()}
        scores[key]={k:{"grade":a["grade"],"route":a["route"],"ms":a["elapsed_ms"]} for k,a in v.items()}
        group=c["group"]
        if group not in groups:groups[group]={k:Counter() for k in v}
        for k,a in v.items():groups[group][k][a["grade"]]+=1
        mark=v["after"]["grade"]
        expected="Defer" if c["expected"] is None else f'{c["expected"]} from {c["choices"]} alternatives and {c["slots"]} positions'
        lead=c["prompt"].split(".")[0]
        label=f"{key} · {lead[:65]}"
        cases.append(dict(name=label,group=HEADINGS[group],expected=expected,predicted=v["after"]["route"],outcome=mark,
                          correct=mark in ("Correct count and roles","Correct deferral"),
                          details=dict(prompt=c["prompt"],expected=expected, guard=c["reason"], results=scores[key],
                               returned=t.get("answer"), bound_choices_and_positions=role_inputs(t),graph=t.get("contract_id"),
                               routing_reason=t.get("reason"),stages=[s for s in t.get("stages",[]) if s["name"] in
                               ("bind","admission","choice_node_0","choice_node_1","choice_node_2","finish") or "role" in s["name"]])))
        pairs.append(dict(id=key,name=label,prompt=c["prompt"],baseline=v["before"],candidate=v["after"]))
    metrics=[]
    for group,arms in groups.items():
        wanted="Correct deferral" if "controls" in group.lower() else "Correct count and roles"
        n=sum(arms["after"].values())
        value=" → ".join(f"{arms[k][wanted]}/{n}" for k in ("before","code-only","after"))
        metrics.append(dict(label=HEADINGS[group],value=value,scope="Original system → updated software with old memory → automatic teaching on the growing ANPM."))
    for route in ("ANPM only","Offline deferral"):
        ms=[r["after"]["ms"] for r in scores.values() if r["after"]["route"]==route]
        if ms:
            metrics.append(dict(label=route,value=f"{median(ms):.3f} ms",scope=f"Median single-call desktop elapsed time across {len(ms)} requests on the final memory. Includes first-request initialization."))
    groups_plain={g:{a:dict(v) for a,v in av.items()} for g,av in groups.items()}
    write(HERE/"scores.json",dict(groups=groups_plain,cases=scores))
    def count(group):
        arm=groups[group]["after"]
        return f'{arm["Correct count and roles"]+arm["Correct deferral"]}/{sum(arm.values())}'
    result=f'Coached questions {count("Coached source")}, original controls {count("Original controls")}, changed numbers {count("New quantities, coached wording")}, independent wording {count("Independent new wording")}, independent controls {count("Independent controls")}.'
    if "Reserve new wording" in groups:
        result+=f' Final sealed questions {count("Reserve new wording")} and controls {count("Reserve controls")}.'
    overview=dict(purpose="Can Inkling supply the language that connects choices per position and number of positions to ANPM’s existing counting procedure?",
         architecture="The existing numerical pathway raises alternatives per position to the number of positions. The language route must bind both values and preserve order, full occupancy, independence and repeatability.",
         baseline="The growing ANPM previously contained the count graph. All evaluation requests start with an empty conversation and an unreachable teacher.",
         candidate="The growing store is reopened after ordinary Inkling teaching. A third arm runs the current serving code with the original memory.",
         method="The six source questions were previously missed and intentionally used for coaching. Six additional requests use changed quantities. The independent wording and boundary panels were written before the lessons and remained outside training.",
         result=result,limits="A correct count needs both correct executed operand roles. A deferral is credited for a control only. Each elapsed time is one observation.")
    src=["evaluation/"+n for n in ("freeze.json","panel.json","before.json","code-only.json","after.json","scores.json","README.md")]
    if (HERE/"reserve/after.json").exists():src+=["evaluation/reserve/"+n for n in ("freeze.json","panel.json","before.json","after.json","code-only.json")]
    if (HERE/"presentation/after.json").exists():
        src+=["evaluation/presentation/"+n for n in ("freeze.json","panel.json","before.json","after.json","code-only.json")]
        overview["method"] += " Six additional diagnostic cases move the question between beginning and end, change the numbers, case and spacing, and preserve each assertion."
        overview["limits"] += " The presentation test was specified after inspecting the normalization design. It is distinct from the independently written questions."
    if (STUDY/"memory.json").is_file():
        memory=read(STUDY/"memory.json")
        for k,label in (("resident_python_pathway_store_bytes","Resident record store"),("packed_index_bytes","Packed C++ record index"),
                        ("checkpoint_bytes","SSD pathway checkpoints"),("context_links_file_bytes","SSD dendrite files"),("teaching_journal_apparent_bytes","SSD teaching journal")):
            metrics.append(dict(label=label,value=f'{memory["before"][k]:,} → {memory["after"][k]:,} B',
                scope="Reopened study snapshots. Each line names the measured structure. Process RSS, model weights and renderer are outside these measurements."))
        src.append("memory.json")
    if (HERE/"after-frames.json").is_file():
        src.extend(["evaluation/after-frames.json","evaluation/presentation/after-frames.json"])
        totals={}
        for sub in [HERE,HERE/"presentation"]:
            frame=read(sub/"after-frames.json")
            assert not frame["contacts"] and frame["panel_sha256"]==read(sub/"freeze.json")["panel_sha256"]
            for case,r in zip(read(sub/"panel.json")["rows"],frame["rows"],strict=True):
                assert case["id"]==r["id"]
                subtotal=totals.setdefault(case["group"],[0,0]);subtotal[1]+=1
                subtotal[0]+=grade(case,r) in ("Correct count and roles","Correct deferral")
        for group,(good,num_cases) in totals.items():
            metrics.append(dict(label="Frame release · "+HEADINGS[group],value=f"{good}/{num_cases}",
                scope="First frozen 67-record release. Coupled numerical checks applied. Score recorded before final release and before opening the separate reserve."))
    if (HERE/"shadow-after.json").is_file():
        advisory=read(HERE/"shadow-after.json")
        for group in ("Independent new wording","Reserve new wording","Independent controls","Reserve controls"):
            if group not in advisory["groups"]:continue
            item=advisory["groups"][group]
            control="controls" in group.lower()
            hypothesis_count=item["results"].get("pair on control" if control else "both roles correct",0)
            name="Hypotheses on controls" if control else "Both operands correct"
            metrics.append(dict(label="Shadow · "+HEADINGS[group],value=f'{hypothesis_count}/{item["n"]} · {name}',
               scope=f'The shadow model trained on {advisory["review_count"]} unique qualified records. Its hypotheses cannot authorize inference or earn answer credit.'))
        src.extend(["evaluation/shadow-before.json","evaluation/shadow-after.json","role-cues/protocol.md"])
    if (HERE/"post-veto-regression.json").is_file():
        src.append("evaluation/post-veto-regression.json")
        for sub in ("","presentation/","reserve/"):
            src+=["evaluation/"+sub+name for name in ("code-only-veto.json","after-veto.json")]
        overview["method"] += " Displayed times use the final serving guard; the post-veto regression also compares every result to the earlier scored release."
    if (STUDY/"native/inference-roles.png").is_file():
        src.append("native/inference-roles.png")
    manifest=dict(schema="anpm.desktop-study.v1",iteration="choice-role-teaching",title=TITLE,description=overview["purpose"],
                  overview=overview,arm_names=["Before teaching · offline","After teaching · offline"],cases=cases,pairs=pairs,metrics=metrics,
                  method=[dict(label="Serving",value="The counting graph must execute both numbered inputs in the expected order and return the enumerated answer. Run traces check zero Inkling positions."),
                          dict(label="Isolation",value="Each arm starts a new Linux network namespace, disables the teacher and reopens a disposable copy of the saved store. Every Internet socket attempt is recorded."),
                          dict(label="Controls",value="Changes to repetition, order, occupancy or scope require deferral. Any local answer here is flagged for inspection.")],sources=src)
    write(STUDY/"desktop-study.json",manifest)
    # Human-inspected foreground Inkling answers. Each original visibly gives
    # exactly the independently enumerated result. Retain that exact observation.
    labels=["puzzle lock","tag printer","controller signal","warning lamps","single-slot label","recording"]
    before_notes={"P1":"Inkling explicitly evaluates four cubed as 64.","P2":"Inkling explicitly evaluates three to the fifth as 243.",
                  "P3":"Inkling explicitly evaluates six squared as 36.","P4":"Inkling returns exactly 64 distinct warnings.",
                  "P5":"Inkling returns exactly seven labels.","P6":"Inkling explicitly evaluates five cubed as 125."}
    connected=[]; review_measurements=[]; review_files=[]
    for case in cases[:6]:
        k=case["name"].split(" · ",1)[0]
        reviews=[]
        for source in sorted((STUDY/"acquisition").glob(f"*/{k}.json")):
            receipt=read(source)
            if "created_at" not in receipt or "updated_at" not in receipt or not receipt.get("review_of"):
                continue
            elapsed=(receipt["updated_at"]-receipt["created_at"])*1000
            if elapsed<0: raise ValueError("Invalid primary review interval")
            reviews.append(dict(version=source.parent.name,decision=receipt["decision"],
                reason=receipt["reason"],queue_to_decision_ms=round(elapsed,3),teacher_receipt=receipt["teacher_id"]))
            review_files.append(os.path.relpath(source,STUDY/"connected"))
        if reviews:
            case["details"]["background_reviews"]=reviews
            review_measurements.append(dict(label=f"{k} · background review",value=f'{reviews[-1]["queue_to_decision_ms"]/1000:.2f} s',
                scope=f'Last recorded revision, from enqueue to durable {reviews[-1]["decision"]} decision, including queue wait. These clocks can overlap. See the case for all reviews.'))
    for n,row in enumerate([r for r in rows if r["case"]["group"]=="Coached source"]):
        c=row["case"];key=c["id"];f=STUDY/"acquisition"/f"{key}-foreground.json";j=read(f);tr=j["run"]
        assert j["prompt"]==c["prompt"] and tr["route"]=="inkling" and re.search(rf'\b{c["expected"]}\b',tr["answer"])
        a=dict(route="ANPM → Inkling fallback",grade="Correct teacher answer",elapsed_ms=j["wall_ms"],positions=tr["prompt_rows"]+tr["decode_rows"],answer=tr["answer"],reason=before_notes[key],timing_scope="Full teacher-first desktop route as recorded during acquisition.")
        dest=dict(id=key,name=f"{key} · {labels[n]}",prompt=c["prompt"],baseline=a,candidate=arm_view(c,row["arms"]["after"]))
        connected.append(dest)
    times=STUDY/"connected";times.mkdir(exist_ok=True)
    total_positions=sum(entry["baseline"]["positions"] for entry in connected)
    route_metrics=[dict(label="Coached requests",value=count("Coached source"),scope="Answered locally with the correct count and both operand bindings."),
        dict(label="Inkling positions · foreground",value=f"{total_positions:,} → 0",scope="Sum of prompt plus decode positions in six native fallbacks, then six disconnected requests. Background teaching is metered separately.")]
    connected_overview=dict(overview,purpose="How long did the actual teacher-first requests take, and can the trained router now execute them locally?",baseline="The original foreground ANPM miss called Inkling. The table shows the native answer, wall time and prompt + decode positions.",
       candidate="The post-teaching arm repeats each exact question against the taught store with Inkling disconnected.",result=f"{count('Coached source')} taught questions answered locally; Inkling answered the six initial requests.",
       limits="These six questions supplied the lessons and are repeats. The teacher-first measurement includes the model call and foreground routing. It excludes subsequent background teaching.")
    new=dict(manifest,title="Teacher fallback and trained response on the six requests",description=connected_overview["purpose"],
        overview=connected_overview,arm_names=["ANPM → Inkling fallback","Taught ANPM · offline"],pairs=connected,cases=cases[:6],metrics=route_metrics+review_measurements,
        sources=["../acquisition/"+p["id"]+"-foreground.json" for p in connected]+["../evaluation/after.json","../evaluation/scores.json"]+(["../evaluation/after-veto.json"] if (HERE/"after-veto.json").is_file() else [])+review_files)
    write(times/"desktop-study.json",new)
    print(result)
if __name__=="__main__":main()
