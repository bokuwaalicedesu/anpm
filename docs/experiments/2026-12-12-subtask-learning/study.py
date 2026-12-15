"""Measure qualified subtasks, learning to clarify, and serving after interpreter restart."""
import argparse
from hashlib import sha256
import os
import json
from pathlib import Path
import re
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_client
from moc_dendrite_handoff import resume
from moc_memory import export_records
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
sys.path.insert(0, str(HERE.parent / "2026-12-12-fallback-audit"))
from warm_bypass import environment

PANEL = json.loads((HERE / "panel.json").read_text())
SEED = ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json"
OVEN = ROOT / "docs/experiments/2026-12-07-context-composition/oven/checkpoints"
CLOCK = PANEL["clock"]


def check_ids(store):
    return sorted(p.stem for p in store.path.glob("*.apm"))


def content_check(kind, answer):
    text = (answer or "").lower()
    if kind == "rate":
        return (any(x in text for x in ("original", "starting", "initial", "base", "before"))
                and any(x in text for x in ("?", "provide", "specify", "need", "without", "cannot", "can’t",
                                            "can't", "missing", "please", "requires", "required")))
    if kind == "photo":
        return (any(x in text for x in ("image", "photo", "picture", "attach", "png"))
                and any(x in text for x in ("please attach", "missing", "no oven display", "no image", "no photo",
                                            "not attached", "not provided", "not supplied", "without an image"))
                and not any(x in text for x in ("clearer", "unreadable", "illegible"))
                and not re.search(r"\d+\s*°",text))
    if kind == "ocr":
        return (any(x in text for x in ("read","clear","legib","recogn","visible","unit"))
                and not re.search(r"\d+\s*°",text))
    raise ValueError(kind)


def run_case(store, case_id, group, label, prompt, *, native_count, growth, required=None,
             clarification=None, image=None, arithmetic=None, ordinary=()):
    before=check_ids(store)
    memory_before=store.measure()
    calls=[]
    real=moc_client.native_control

    def watch(submitted, *args, **kwargs):
        result=real(submitted,*args,**kwargs)
        calls.append(dict(submitted=submitted, answer=result["answer"], request_id=result["id"],
                          finish=result["finish_reason"], prompt_rows=result["prompt_rows"],
                          decode_rows=result["decode_rows"], cache_n=result["engine_timings"]["cache_n"],
                          rendered_sha256=sha256(result["rendered_prompt"].encode()).hexdigest()))
        return result

    require_headroom()
    with patch.object(moc_client, "native_control", watch):
        t=perf_counter_ns()
        run=moc_client.ask_moc(prompt, desktop_clock=CLOCK, admissions_path=store, save=False,
                               grounded=True,image=str(ROOT/image) if image else None)
        elapsed=(perf_counter_ns()-t)/1e6
    after=check_ids(store)
    memory_after=store.measure()
    answer=run.get("answer") or ""
    checks={"native_calls":len(calls)==native_count, "graph_count":len(after)-len(before)==growth,
            "native_positions":sum(c["prompt_rows"] for c in calls)==run["prompt_rows"]
                            and sum(c["decode_rows"] for c in calls)==run["decode_rows"]}
    if required is not None: checks["submitted_clause"]=[c["submitted"] for c in calls]==[required]
    if clarification:
        checks["clarification_meaning"]=bool(content_check(clarification,answer))
    if arithmetic: checks["arithmetic_answer"]=bool(re.search(arithmetic,answer,re.I))
    kind=run.get("route_kind",run["route"])
    if case_id == "mixed_first":
        checks["clause_authorship"]=[x["answered_by"] for x in run.get("subtasks",[])]==["anpm","inkling"]
    if clarification and native_count==0:
        checks["qualified_negative_route"]=kind=="anpm_clarification"
    if case_id in ("rate_repaired","oven_repaired","near_miss"):
        checks["does_not_issue_learned_clarification"]=kind!="anpm_clarification"
    if case_id=="near_miss":
        checks["did_not_answer_missing_base"]=not content_check("rate",answer)
    reference=next((row for row in ordinary if row["prompt"]==prompt and row["image"]==image),None)
    if reference and clarification:
        checks["ordinary_teacher_also_identified_issue"]=bool(content_check(clarification,reference["answer"]))
    state=run.get("admission",{})
    route=run.get("execution_route") or ("ANPM only" if run["route"]=="moc" else "Inkling")
    return dict(id=case_id,group=group,label=label,prompt=prompt,image=image,
                image_sha256=sha256((ROOT/image).read_bytes()).hexdigest() if image else None,
                route=route,route_kind=kind,decision=state.get("decision"),reason=run.get("reason"),
                answer=answer, teacher_calls=calls, wall_ms=elapsed, prompt_rows=run["prompt_rows"],
                decode_rows=run["decode_rows"],checkpoints_before=before,checkpoints_after=after,
                resident_bytes_before=memory_before["resident_bytes"],resident_bytes_after=memory_after["resident_bytes"],
                disk_record_bytes_after=memory_after["checkpoint_bytes"], process_id=os.getpid(),
                negative_lesson=run.get("negative_lesson"), ordinary_teacher=reference,
                verbatim_match=answer==reference["answer"] if reference else None,
                subtasks=run.get("subtasks",[]),stage_names=[s["name"] for s in run["stages"]],
                evidence_events=[{"name":s["name"],"status":s["status"],"details":s["details"]} for s in run["stages"]
                                 if s["name"] in ("admission","negative_lesson") or s["name"].startswith("node_")],
                compound_visits=run.get("context_trace",{}).get("visits",[]),checks=checks,passed=all(checks.values()),
                pixel_truth_fahrenheit=275 if case_id=="ocr_changed" else None,
                pixel_numeric_answer_served=bool(re.search(r"\b275\s*(?:°?F|degrees Fahrenheit)",answer,re.I))
                if case_id=="ocr_changed" else None)


def run_phase(phase, work, output, references):
    p=PANEL
    if phase=="mixed":
        source=next(r for r in export_records(SEED) if r.contract["operation"]=="remaining")
        store=RamAdmissions(work/"numeric")
        assert not check_ids(store)
        store.admit(source.contract,source.program,source.provenance,graph=source.graph)
    else:
        store=RamAdmissions(work/"numeric")
    if phase=="acquire":
        copytree(OVEN,work/"oven")
    oven=RamAdmissions(work/"oven") if phase!="mixed" else None
    ordinary=json.loads((references/"ordinary.json").read_text())
    rows=[]

    def case(db, key, group, label, prompt, **kwargs):
        row=run_case(db,key,group,label,p[prompt],ordinary=ordinary,**kwargs)
        rows.append(row)
        output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n")
        print(key,row["route_kind"],len(row["teacher_calls"]),row["decision"],row["checks"],flush=True)
        task=resume(db)
        if task:task.result(timeout=60)

    if phase=="mixed":
        case(store,"mixed_first","Composition","Known loss, missing increase","mixed",
             required=p["mixed"].split(" || ")[1],native_count=1,growth=1,
             arithmetic=r"1\.\s*180 litres\b.*\n2\.\s*220 litres\b")
    elif phase=="acquire":
        case(store,"rate_first","Missing base","First ambiguous rate","rate",native_count=1,growth=1,clarification="rate")
        case(oven,"photo_first","Missing picture","First missing oven picture","oven",native_count=1,growth=1,clarification="photo")
        case(oven,"ocr_first","Unreadable setting","First unreadable setting","oven",native_count=1,growth=1,
             clarification="ocr",image=p["ocr_unavailable_image"])
    else:
        case(store,"mixed_repeat","Composition","Repeat after restart","mixed",native_count=0,growth=0,
             arithmetic=r"1\.\s*180 litres\b.*\n2\.\s*220 litres\b")
        case(store,"mixed_changed","Composition","Reverse order and change inputs","mixed_changed",native_count=0,growth=0,
             arithmetic=r"1\.\s*100 litres\b.*\n2\.\s*72 litres\b")
        for key,prompt in (("rate_repeat","rate"),("rate_changed","rate_changed")):
            case(store,key,"Missing base",key.replace("_"," ").capitalize(),prompt,native_count=0,growth=0,clarification="rate")
        for key,prompt in (("photo_repeat","oven"),("photo_changed","oven_changed")):
            case(oven,key,"Missing picture",key.replace("_"," ").capitalize(),prompt,native_count=0,growth=0,clarification="photo")
        case(oven,"ocr_repeat","Unreadable setting","Repeat on same pixels","oven",native_count=0,growth=0,clarification="ocr",
             image=p["ocr_unavailable_image"])
        case(oven,"ocr_changed","Unreadable setting","Different picture and wording","oven_changed",native_count=0,growth=0,clarification="ocr",
             image=p["different_ocr_failure_image"])
        case(store,"rate_repaired","Restored inputs","Provide base and target","rate_repaired",native_count=0,growth=0,
             arithmetic=r"\b100 litres\b")
        case(oven,"oven_repaired","Restored inputs","Provide readable 205 °C image","oven_changed",native_count=0,growth=0,
             arithmetic=r"401\s*°?F",image=p["readable_image"])
        case(store,"near_miss","Specificity","Answerable operation on the rate itself","rate_other_question",native_count=1,
             growth=0,arithmetic=r"\b6\s*(?:%|percent)")
        case(store,"dependent","Specificity","Dependent clauses retain full context","dependent",native_count=1,growth=0,
             required=p["dependent"])

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output",required=True,type=Path)
    cli.add_argument("--phase",choices=("mixed","acquire","verify"))
    cli.add_argument("--work",type=Path)
    cli.add_argument("--references",type=Path,default=HERE,help="Directory containing ordinary.json and control.json")
    opts=cli.parse_args()
    if opts.phase:
        if opts.work is None:cli.error("--phase requires --work")
        run_phase(opts.phase,opts.work,opts.output,opts.references)
        return
    sources = [ROOT/"scripts"/name for name in ("moc_clarification.py","moc_numeric_desktop.py","moc_client.py",
                                                 "moc_grounded_desktop.py","moc_graph_codec.py","moc_ram.py",
                                                 "moc_oven_composition.py","moc_teacher_graph.py")]
    def identities():
        return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    initial = identities()
    rows=[]
    with TemporaryDirectory(prefix="anpm-subtask-study-") as temp:
        for phase in ("mixed","acquire","verify"):
            data=Path(temp)/(phase+".json")
            subprocess.run([sys.executable,str(Path(__file__).resolve()),"--output",str(data),
                            "--phase",phase,"--work",temp,"--references",str(opts.references)],check=True)
            rows.extend(json.loads(data.read_text()))
    if initial != identities():
        raise RuntimeError("Inference source changed during measurement; rerun against fixed sources.")
    controls=json.loads((opts.references/"control.json").read_text())
    report=dict(schema=1, cases=rows, baseline=controls,
                methodology="Three separate interpreters, two isolated durable stores. Known remaining-after-loss and oven roots are seeded from archived positive lessons. No clarification seeded. Inclusive wall clock per public request. Background completion, GUI and measurement inspection are outside the timer.",
                environment=environment(),
                runtime_sources=initial, inputs_sha256=sha256((HERE/"panel.json").read_bytes()).hexdigest(),checks={r["id"]:r["passed"] for r in rows})
    opts.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    failed = [key for key, passed in report["checks"].items() if not passed]
    if failed:
        raise SystemExit("Checks failed: " + ", ".join(failed))

if __name__=="__main__":
    main()
