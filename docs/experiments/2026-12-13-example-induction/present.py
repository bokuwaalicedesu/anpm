"""Make the frozen evidence and wording failures inspectable in the native study archive."""
from pathlib import Path
import json
import subprocess
from xml.sax.saxutils import escape
from statistics import median

from snapshot import HERE
TITLE="Learn a new unit from examples, then price a purchase"
ARMS=("relocated","without-price","without-conversion","without-decoy")
def read(p):return json.loads(p.read_bytes())
def write(p,obj):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
def metric(label,value,scope):return dict(label=label,value=str(value),scope=scope)
def fraction(rows):return f"{sum(r['verified'] for r in rows)}/{len(rows)}"
def rows(arm,kind):return [r for r in arm["results"] if r["kind"]==kind]
def text_line(x,y,value,size=18,bold=False,color="#183d33"):
    return f'<text x="{x}" y="{y}" font-family="DejaVu Sans" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(str(value))}</text>'
def crop(s,at=68):
    s=str(s or "")
    return s if len(s)<=at else s[:at-1]+"…"

def timing(row):
    answered=row["http"]["status"]=="answered"
    return dict(route="ANPM only" if answered else "ANPM deferred",grade=row["outcome"].capitalize(),elapsed_ms=row["public_ms"],positions=0)

def flow(case,data,pre,initial=False,post_title="After repaired qualification"):
    section="first" if initial else ("before" if pre else "after")
    path=HERE/"assets/cases"/case/section
    path.mkdir(parents=True,exist_ok=True)
    receipt=data["http"];ops=receipt.get("pathways") or []
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="660" height="360" viewBox="0 0 660 360">',
           '<rect width="660" height="360" fill="#f4f7f2"/>',
           text_line(24,39,"First qualification" if initial else ("Before learning" if pre else post_title),27,True),
           text_line(24,71,crop(data['prompt'],73),16)]
    if len(ops)==2:
        produced=ops[0];used=ops[1];edge=receipt["connections"][0];total=receipt["outputs"]["subtotal_cents"]
        cards=(("1   Learned unit conversion",f"{produced['matched_alias']}  ·  {produced['graph_id'][:12]}",
            f"{list(produced['inputs'].values())[0]} counted → {edge['value']} individual items"),
            ("2   Existing line subtotal",f"Price × quantity  ·  {used['graph_id'][:12]}",f"quantity = {edge['value']}  →  ${total//100}.{total%100:02d}"))
    else:
        cards=(("1   Context and unit binding","Look up an admitted source for the counted unit.",None),
               ("2   Deferred",crop(receipt.get("reason"),67),"Teacher disconnected during the test"))
    for i,(title,detail,last) in enumerate(cards):
        y=94+118*i
        parts.extend([f'<rect x="24" y="{y}" width="612" height="94" rx="9" fill="{("#e1ede8","#e2ebf0")[i]}" stroke="#b7c9bc"/>',
               text_line(40,y+28,title,21,True),text_line(40,y+53,detail,16),text_line(40,y+77,last or "",16)])
        if not i:parts.append(f'<path d="M82 {y+95}v19m-5 -5l5 5 5 -5" fill="none" stroke="#16765d" stroke-width="3"/>')
    parts.extend([text_line(25,335,f"Desktop request {data['public_ms']:.3f} ms   ·   HTTP {data['api_ms']:.3f} ms   ·   0 model calls",15),'</svg>'])
    vector=HERE/"figures"/f"{case}-{section}.svg";vector.parent.mkdir(exist_ok=True);vector.write_text("\n".join(parts))
    subprocess.run(["gdk-pixbuf-thumbnailer","-s","660",str(vector),str(path/"path.png")],check=True)
    (path/"answer.txt").write_text((receipt.get("answer") or receipt.get("reason") or "")+"\n")

def main():
    sets={};cases=[];pairs=[];metrics=[];source_files=["README.md","panel.json","panel.sha256","quantity-prompts.json","independent/lesson.txt","independent/panel.json","personal-before.json"]
    for c,base in (("Primary",HERE),("Independent",HERE/"independent")):
        before_file=base/"runs/before.json" if c=="Primary" else base/"before.json"
        before=read(before_file)
        source_files.append(str(before_file.relative_to(HERE)))
        tests={"before":before,"first-admission":read(base/"runs/relocated.json")}
        source_files.append(str((base/"runs/relocated.json").relative_to(HERE)))
        for k in ARMS:
            f=base/"repair/runs"/(k+".json")
            if f.is_file():
                tests[k]=read(f);source_files.append(str(f.relative_to(HERE)))
            elif k!="relocated":
                historical=base/"runs"/(k+".json")
                tests["first-admission · "+k]=read(historical)
                source_files.append(str(historical.relative_to(HERE)))
        sets[c]=tests;main_arm=tests["relocated"]
        nums=main_arm["numeric_induction"]
        initial_rows=rows(tests["first-admission"],"supported")
        metrics.extend([metric(c+" · initially correct",fraction(initial_rows),f"{sum(row['http']['status']=='answered' and not row['verified'] for row in initial_rows)} wrong local acceptances on v1"),
            metric(c+" · purchase wording",fraction(rows(main_arm,"supported")),"Fresh complete prompts through HTTP and the desktop path"),
            metric(c+" · negatives deferred",fraction(rows(main_arm,"controls")),"Includes unrelated, ambiguous or unsupported scopes in this panel"),
            metric(c+" · arithmetic oracle",(f"{sum(n['correct'] for n in nums)}/{len(nums)}" if nums else "No admitted program"),"Direct evaluation of the learned program at frozen count values, including guarded boundaries"),
            metric(c+" · quantity wording",fraction(rows(main_arm,"quantity")),"Independent count sentences require the language binder as well as the learned program")])
        if nums:
            metrics.append(metric(c+" · compiled mapping",nums[-1].get("program","See boundary results"),"Exact numerical instruction bytes in hexadecimal. The RAM index and evidence consume additional space."))
        for arm,report in tests.items():
            for row in report["results"]:
                key=c.lower()+"-"+row["id"]
                cid=key if arm=="relocated" else arm+"-"+key
                details=dict(prompt=row["prompt"],oracle=row["oracle"],http_status=row["http"].get("status"),reason=row["http"].get("reason"),
                     ordinary_route=row["public"]["route"],ordinary_answer=row["public"].get("answer"),paths=row["http"].get("pathways",[]),links=row["http"].get("connections",[]),
                     api_ms=row["api_ms"],desktop_ms=row["public_ms"],teacher_attempts=report["model_socket_attempts"])
                if arm=="relocated" and row["kind"]=="supported":
                    initial=next(v for v in before["results"] if v["id"]==row["id"])
                    details.update(first_answer=initial["http"].get("answer") or initial["http"].get("reason"),second_answer=row["http"].get("answer") or row["http"].get("reason"))
                    pairs.append(dict(id=key,name=c+" · "+row["id"],prompt=row["prompt"],baseline=timing(initial),candidate=timing(row),diagnosis=row["http"].get("reason") or "The learned quantity fed the earlier unit-price calculation."))
                    flow(key,initial,True);flow(key,row,False)
                    earlier=next(v for v in tests["first-admission"]["results"] if v["id"]==row["id"])
                    flow(key,earlier,False,initial=True)
                cases.append(dict(name=cid,group=c+" · "+arm+" · "+row["kind"],expected=row["expected"],predicted=row["outcome"],correct=row["verified"],details=details))
    main=sets["Primary"]["relocated"];other=sets["Independent"]["relocated"]
    def summary(arm):return fraction(rows(arm,"supported"))
    ordinary_times=[r["public_ms"] for r in rows(main,"supported") if r["verified"]]
    metrics.append(metric("Median local execution",f"{median(ordinary_times):.3f} ms" if ordinary_times else "No served cases","Primary correctly answered purchases, one wall observation per prompt; no teacher-call timing mixed in"))
    reserve=read(HERE/"repair/runs/sealed-reserve.json")
    metrics.extend([metric("Fresh repair reserve · purchases",fraction(rows(reserve,"supported")),"Additional wording and numbers frozen before repair"),
                    metric("Fresh repair reserve · negatives",fraction(rows(reserve,"controls")),"Outside pricing or conditional scope")])
    source_files.extend(["repair-reserve.json","repair/runs/sealed-reserve.json","runs/original-on-repair-reserve.json","primary-api.json","independent/independent-api.json","repair/relocation/verified.json","independent/repair/independent-api.json","repair/primary-api.json","repair/runs/numeric-sweep.json","independent/runs/v1-numeric-sweep.json"])
    extra_panels=[("Fresh repair reserve",reserve)]
    trial_file=HERE/"replication/after.json"
    if trial_file.is_file():
        trial=read(trial_file)
        extra_panels.append(("Prospective third unit",trial))
        metrics.extend([
            metric("Prospective third unit · purchase",fraction(rows(trial,"supported")),"One completely new term, numerical relationship and unseen purchase after the learner was frozen"),
            metric("Prospective third unit · guarded control",fraction(rows(trial,"controls")),"Per-strip pricing must not use the loose-item price input")])
        source_files.extend(["replication/acquisition.json","replication/learner-freeze.json","replication/lesson.txt","replication/panel.json","replication/frozen.sha256","replication/before.json","replication/after.json"])
        third_before=rows(read(HERE/"replication/before.json"),"supported")[0]
        third_after=rows(trial,"supported")[0]
        key="replication-"+third_after["id"]
        pairs.append(dict(id=key,name="Prospective third unit · "+third_after["id"],prompt=third_after["prompt"],
            baseline=timing(third_before),candidate=timing(third_after),
            diagnosis="The new term was learned from a different prose source. Its quantity fed the earlier item-price pathway."))
        flow(key,third_before,True)
        flow(key,third_after,False,post_title="After teaching a third unit")
    for group,report in extra_panels:
        for row in report["results"]:
            result=row["http"]
            test_name=("replication-"+row["id"]) if group=="Prospective third unit" else group+" "+row["id"]
            cases.append(dict(name=test_name,group=group+" · "+row["kind"],expected=row["expected"],
                predicted=row["outcome"],correct=row["verified"],details=dict(
                    prompt=row["prompt"],oracle=row["oracle"],answer=row["public"].get("answer"),
                    route=row["public"]["route"],reason=result.get("reason"),
                    pathways=result.get("pathways",[]),connections=result.get("connections",[]),
                    api_ms=row["api_ms"],desktop_ms=row["public_ms"],model_socket_attempts=report["model_socket_attempts"],
                    **({"first_answer":third_before["http"].get("reason"),"second_answer":result.get("answer")} if test_name=="replication-T1" else {}))))
    source_files.extend(["repair/runs/wording-diagnostic.json","repair/learner-freeze.json"])
    for group in [HERE/"promotion",*sorted((HERE/"promotion").glob("*"))]:
        verdict=group/"promotion.json"
        tested=group/"personal-answer.json"
        if not (verdict.is_file() and tested.is_file()):
            continue
        record=read(tested)
        source_files.extend([str(verdict.relative_to(HERE)),str(tested.relative_to(HERE))])
        if "http" not in record or "correct" not in record:
            continue
        name=read(verdict)["admission"]["aliases"][0].capitalize()+" · personal deployment"
        result=record["http"]
        metrics.append(metric(name,result.get("answer"),f"Teacher-disconnected request to the personal store, {record['desktop_ms']:.3f} ms via the desktop entry"))
        cases.append(dict(name=name,group="Personal ANPM · durable admission",expected="answer",predicted=result.get("status"),correct=bool(record["correct"]),
            details=dict(prompt=record["prompt"],expected=record["independent_expected"],answer=result.get("answer"),
                         edges=result.get("connections"),pathways=result.get("pathways"),http_ms=record["http_ms"],desktop_ms=record["desktop_ms"],
                         teacher_socket_attempts=record["teacher_socket_attempts"])))
    bypass_file=HERE/"replication/bypass/comparison.json"
    if bypass_file.is_file():
        comparison=read(bypass_file)
        baseline=next(row for row in comparison["teacher"] if row["pass"]=="scored")
        local=comparison["anpm_existing_trace"]
        name="Third shop · Inkling only vs ANPM only"
        pairs.append(dict(id="teacher-vs-anpm",name=name,prompt=comparison["question"],
            baseline=dict(route="Inkling only",grade="Correct",elapsed_ms=baseline["wall_ms"],positions=baseline["prompt_positions"]+baseline["decode_positions"]),
            candidate=dict(route="ANPM only",grade="Correct",elapsed_ms=local["public_wall_ms"],positions=0),
            diagnosis="Same question, one scored request per route. Inkling got the shop definition in its system message. Only its second warmed run is counted; per-request cache was disabled."))
        cases.append(dict(name="teacher-vs-anpm",group="Inference comparison",expected="33 items and $41.25",predicted="Both correct",correct=baseline["correct_total"] and local["correct"],
            details=dict(prompt=comparison["question"],first_answer=baseline["answer"],second_answer=local["answer"],method=comparison["method"])))
        metrics.append(metric("Third shop · warmed Inkling bypass",f"{baseline['wall_ms']/1000:.3f} s",
            f"{baseline['prompt_positions']} prompt + {baseline['decode_positions']} decode positions. ANPM {local['public_wall_ms']:.3f} ms, zero teacher calls. One sample per route."))
        source_files.append("replication/bypass/comparison.json")
    if (HERE/"personal-readback.json").is_file():
        source_files.append("personal-readback.json")
    inventory_file=HERE/"personal-after.json"
    source_files.extend(["relocation/verified.json","independent/relocation/verified.json"])
    if inventory_file.is_file():
        inventory=read(inventory_file)
        source_files.append("personal-after.json")
        metrics.append(metric("Active personal pathways",f"{inventory['before_count']} → {inventory['after_count']}","Before and after durable enrollment"))
        metrics.append(metric("Packed checkpoint footprint",f"{inventory['before_bytes']:,} → {inventory['after_bytes']:,} bytes","Measured .apm files only. Each addition holds the four-byte instructions plus contract, indexes and provenance references. Sidecars and process RAM are excluded."))
        metrics.append(metric("Unchanged earlier checkpoint hashes",inventory["before_count"]-len(inventory["changes"]["changed"])-len(inventory["changes"]["removed"]),"Compared with the initial read-only snapshot"))
    else:
        metrics.append(metric("Personal checkpoint inventory",read(HERE/"personal-before.json")["checkpoint_count"],"Read-only inventory before deployment"))
    write(HERE/"assets/views.json",[dict(label="Before and after learning",arms=[dict(directory="before",label="Before teaching"),dict(directory="after",label="After teaching")]),dict(label="First and repaired qualifications",arms=[dict(directory="first",label="First qualification"),dict(directory="after",label="Repaired qualification")])])
    write(HERE/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="example-induction",title=TITLE,
       description="Read a teacher’s examples, infer an executable count rule, then connect it to an existing price calculation.",
       arm_names=["Baseline · route shown per case","Candidate · route shown per case"],
       overview=dict(purpose="Can observations teach an unfamiliar unit and supply the quantity needed for a purchase?",
          architecture="Inkling supplies examples and labels from a prose definition. ANPM searches a bounded integer program family, checks separate challenges, and connects its quantity result to an existing price input.",
          baseline="The earlier price and economics pathways are present. The fictional unit has no admitted record.",
          candidate="The same earlier pathways and one teacher-derived conversion. All request grading runs in a private network namespace.",
          method="Freeze the complete prompts, numbers, controls and a second fictional lesson. Open a relocated checkpoint and then remove one component at a time on separate copies.",
          result=f"The first primary rule treated each sleeve as one item and answered 0/6 correctly. After source-grounded qualification the primary reached {summary(main)}. The independent unit initially served 2/2, then its stricter qualification withheld the graph ({summary(other)}). The sealed repair reserve reached 2/3, and a prospective third unit passed the purchase and per-strip control.",
          limits="Single count, known integer program families, explicit USD per-item pricing, and a bounded English binder. Each latency is one local request."),
       metrics=metrics,cases=cases,pairs=pairs,method=[dict(label="Why the first lesson failed",value="The teacher could reproduce its wrong interpretation on every example. In the initial personal-store qualification copy the primary graph was identity. Production promotion was paused before it could affect personal answers."),dict(label="What the teacher provided",value="Input-output observations, labels and a consumer port. Repaired validation also checks source meaning. The independent oracle and evaluation prompts were held back."),
       dict(label="What the harness supplied",value="The program family, integer input range, fixed example challenges, role spacing, price syntax and typed application boundary were supplied infrastructure."),
       dict(label="Wording",value="A correct numerical program can still defer an unfamiliar sentence. Direct evaluations, quantity prompts and complete purchases are scored separately."),
       dict(label="Ablation",value="Remove the new conversion or the pre-existing price checkpoint to test necessity. Removing an unrelated economics graph tests whether collateral loss was required."),
       dict(label="Time",value="Before measures deferral. After measures either a deferral or an answered request. These paired rows exclude teacher inference unless explicitly labeled Inkling only. A separate prospective comparison times the second warmed bypass against the measured ANPM request.")],sources=source_files))
if __name__=="__main__":main()
