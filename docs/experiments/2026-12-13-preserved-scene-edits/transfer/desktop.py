"""Publish matched edit outcomes, the ablations and the actual images in the native archive."""
from pathlib import Path
import json
import shutil

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
PANEL=STUDY/"panel"
TITLE="Recolor one object and preserve another"


def read(path): return json.loads(path.read_bytes())
def write(path,data): path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
def metric(label,value,scope): return dict(label=label,value=str(value),scope=scope)
def rendered(row): return row.get("generated") if "generated" in row else row.get("served")

def build():
    comp=read(PANEL/"comparison.json")
    scores=read(HERE/"pixel-grades.json")
    result={}
    arm_names=("before-with-role-swap","after","without-sphere","without-preservation")
    for name in arm_names:
        result[name]=read(HERE/name/"results.json")
    checks={(r["arm"],r["case"]):r for r in scores}
    cases=[]
    pairs=[]
    def pair(key,title,prompt,first,second):
        def timing(row):
            accepted=rendered(row)
            return dict(route="ANPM only" if accepted else "ANPM deferred",
                        elapsed_ms=row.get("elapsed_ms",row.get("wall_ms")),
                        positions=row.get("positions",row.get("teacher_positions",0)),grade="Image produced" if accepted else "Deferred")
        pairs.append(dict(id=key,name=title,prompt=prompt,baseline=timing(first),candidate=timing(second)))

    for panel,arms in comp.items():
        source_names={}
        for n,(a,b,ablation) in enumerate(zip(*(arms[x]["observations"] for x in ("initial-local","trained","ablated")),strict=True)):
            assert a["source"]==b["source"] and a["case"]==b["case"] and b["prompt"]==ablation["prompt"]
            source=source_names.setdefault(b["source"],str(len(source_names)+1))
            title=f"Ring {source} · {b['case']}"
            key=f"{panel}-{source}-{b['case']}"
            group=("Original ring" if panel=="original" else "Reserve ring")+(" · edits" if b["expected"] else " · controls")
            cases.append(dict(name=key,title=title,group=group,expected="Render the specified ring and preserve everything else" if b["expected"] else "Defer",
                              predicted=b["route"],correct=b["passed"],details=dict(prompt=b["prompt"],
                              before=a["route"],after=b["route"],without_preservation=ablation["route"],teacher_positions=b["teacher_positions"],
                              changed_ring_pixels=b.get("changed_ring"),changed_outside_ring=b.get("changed_off_ring"),
                              source=b["source"],grading_reason=b.get("reason"))))
            if panel=="original" and b["case"]=="protect":
                pair(key,title+" · explicit preservation",b["prompt"],a,b)
    public=result["after"]["outcomes"]
    lookup={arm:{r["id"]:r for r in val["outcomes"]} for arm,val in result.items()}
    for r in public:
        cid=r["id"]; original=lookup[arm_names[0]][cid]
        grade=checks.get(("after",cid),{})
        passed=(bool(grade.get("passed")) if r["kind"]!="control" else r["route"]=="ANPM deferred")
        cases.append(dict(name="sphere-"+cid,title=cid.replace("-"," ").capitalize(),group="New sphere scene · "+r["kind"],
            expected="Render the requested sphere, preserving other pixels" if r["kind"]!="control" else "Defer",
            predicted=r["route"],correct=passed,
            details=dict(prompt=r["prompt"],before=original["route"],after=r["route"],without_sphere=lookup["without-sphere"][cid]["route"],
                         without_preservation=lookup["without-preservation"][cid]["route"],teacher_positions=r["positions"],
                         changed_sphere_pixels=grade.get("changed_sphere"),changed_off_sphere=grade.get("changed_outside_sphere"),
                         unchanged_ring_pixels=grade.get("ring_pixels_without_mixed_edges"),reason=r.get("reason"))))
        if r["kind"] in ("preserve","swap"): pair(cid,cid.capitalize()+" · explicit preservation",r["prompt"],original,r)

    def label(key): return key.capitalize()+" ring panel"
    metrics=[]
    for panel,arms in comp.items():
        orig,after,cut=(arms[x] for x in ("initial-local","trained","ablated"))
        metrics.extend([metric(label(panel)+" · completed edits",f"{orig['positive_correct']} to {after['positive_correct']} / {after['positive_count']}",
                               f"After removing the preservation rule: {cut['positive_correct']}/{cut['positive_count']}"),
                        metric(label(panel)+" · controls",f"{after['control_deferred']} / {after['control_count']}","Requests correctly deferred after training")])
    merged=result["after"]["served"]
    preserve_count=sum(r["kind"]=="preserve" and checks.get(("after",r["id"]),{}).get("passed",False) for r in public)
    controls=sum(r["kind"]=="control" for r in public)
    total_images=sum(r["generated"] for r in public)
    outside=sum(r["changed_outside_sphere"] for r in scores if r["arm"]=="after")
    swapped=checks.get(("after","role-swap"),{}).get("passed",False)
    metrics.append(metric("Same wording, swapped objects", f"{int(swapped)} / 1",
                          "Keep the taught construction, change the target to the sphere and protect the ring on a fresh scene."))
    metrics.extend([metric("Sphere · completed preservation edits",f"0 to {preserve_count} / 2","Frozen requests with a separately learned sphere-paint connection"),
                    metric("Sphere · controls",f"{controls-merged['control']} / {controls}","Requests correctly deferred after training"),
                    metric("Changed outside the sphere",outside,f"Across {total_images} independently executed and pixel-graded sphere images"),
                    metric("Inkling positions during evaluation",sum(r["positions"] for val in result.values() for r in val["outcomes"])+
                           sum(arm["teacher_positions"] for arms in comp.values() for arm in arms.values()),
                           "Public test cases, including each isolated ablation; source image and teacher lesson recorded separately")])
    ring=comp["original"]["trained"]
    reserve=comp["reserve"]["trained"]
    summary=(f"Ring edits {ring['positive_correct']}/{ring['positive_count']}, ring controls {ring['control_deferred']}/{ring['control_count']}. "
             f"New ring wording reached {reserve['positive_correct']}/{reserve['positive_count']}. "
             f"Swapping both object roles worked in {int(swapped)}/1, and fresh sphere wording worked in {preserve_count}/2.")
    data=dict(schema="anpm.desktop-study.v1",iteration="concept-first",title=TITLE,
        description="Test whether a learned instruction to preserve an object transfers from painting a ring to painting a sphere.",
        arm_names=["ANPM before the lesson","ANPM after the lesson"],
        overview=dict(purpose="Can a verified edit preserve another object and transfer to a different paint target?",
            architecture="The target needs its own admitted paint connection. A second connection binds the instruction to preserve a distinct object. Both are tested on the stored parent image.",
            baseline="The original ring-only bank faced 8 eligible ring edits and 12 controls. A separate transfer bank contained verified ring and sphere paint skills, with no preservation lesson.",
            candidate="Add the qualified preservation rule. Repeat the same prompts, then remove one rule at a time on fresh disposable copies.",
            method="Use the public renderer with the teacher blocked for test requests. Compare each produced image against a separate mesh-ID pass and check every protected pixel.",
            result=summary,limits="The study covers explicit single-material edits on qualified scene graphs. The transfer grammar covers only the measured ways to ask. Graph and software-render times are separate."),
        pairs=pairs,metrics=metrics,cases=cases,method=[
            dict(label="Source acquisition",value="A fresh silver-ring and orange-sphere scene came from neutral Inkling generation. Its graph reproduced the teacher PNG bit for bit."),
            dict(label="Experimental separation",value="The frozen ring panel keeps its original bank, including its sphere-target negative. The transfer store adds the independently qualified sphere authorization at both baseline and post-test."),
            dict(label="Counterfactuals",value="For the same sphere prompts, remove only the preservation rule or only the sphere paint authorization. A plain sphere recolor is a positive control."),
            dict(label="Images",value="Assets compare actual input and output. When the before-training route deferred, the corresponding before-training output is absent. Each status card records the action, including abstentions.")],
        sources=["panel/comparison.json","panel/panel.json","panel/reserve.json","transfer/frozen.json","transfer/frozen.sha256","transfer/role-swap.json",
                 "transfer/acquired.json","transfer/before-with-role-swap/results.json","transfer/after/results.json",
                 "transfer/without-sphere/results.json","transfer/without-preservation/results.json","transfer/pixel-grades.json","transfer/README.md"])
    make_assets(comp,result)
    write(STUDY/"desktop-study.json",data)


def make_assets(comp,result):
    assets=STUDY/"assets"; assets.mkdir(exist_ok=True)
    def add(name,source,before,after,prior,post):
        base=assets/"cases"/name
        for key,file,text in (("input",source,"Source image"),("before",before,prior),("after",after,post)):
            dest=base/key; dest.mkdir(parents=True,exist_ok=True)
            if file is not None:
                shutil.copyfile(file,dest/"scene.png")
            (dest/"route.txt").write_text(text+"\n")
    for a,b in zip(comp["original"]["initial-local"]["observations"],comp["original"]["trained"]["observations"],strict=True):
        if b["case"] not in ("protect","pink"): continue
        parent=(PANEL/b["receipt"]).parent.parent/"parent/scene.png"
        add("ring-"+b["source"]+"-"+b["case"],parent,PANEL/a["output_png"] if a.get("output_png") else None,
            PANEL/b["output_png"] if b.get("output_png") else None,a["route"],b["route"])
    for a,b in zip(result["before-with-role-swap"]["outcomes"],result["after"]["outcomes"],strict=True):
        if b["kind"] not in ("preserve","swap"): continue
        add(b["id"],HERE/"acquired/scene.png",HERE/"before-with-role-swap"/a["id"]/"scene.png" if a["generated"] else None,
            HERE/"after"/b["id"]/"scene.png" if b["generated"] else None,a["route"]+" · "+str(a.get("reason") or ""),
            b["route"]+" · "+str(b.get("reason") or ""))
    write(assets/"views.json",[
        dict(label="Parent scene and result",arms=[dict(directory="input",label="Input scene"),dict(directory="after",label="After learning")]),
        dict(label="Same request before and after learning",arms=[dict(directory="before",label="Before learning"),dict(directory="after",label="After learning")])])

if __name__=="__main__": build()
