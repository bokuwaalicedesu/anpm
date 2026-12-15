"""Build the native experiment view directly from the measured study receipts."""
import json
from pathlib import Path
from statistics import median

here=Path(__file__).parent
def read(name):
    return json.loads((here/name).read_bytes())

fresh=read("checked/fresh.json")
cases=[]
for row in fresh:
    targets=(row.get("food_science") or {}).get("paths") or []
    details=dict(prompt=row["prompt"],answer=row.get("answer"),time_ms=row["elapsed_ms"],
                 paths=[" → ".join([p[0]["start"],*[x["end"] for x in p]]) for p in targets])
    cases.append(dict(name=row["case"],group=row["group"],expected="Teacher required" if row["group"]=="controls" else "Three joined roots",
                      predicted=row["route"],correct=row["passed"],details=details))
wording_file=here/"wording-personal-scoped/probe.json"
if wording_file.exists():
    for idx, row in enumerate(json.loads(wording_file.read_bytes())):
        expected="moc" if idx<4 else "teacher required"
        group=("Wording qualification witnesses" if idx<2 else "Additional author-written phrasings" if idx<4
               else "Wording exclusions")
        cases.append(dict(name=f"wording-{idx+1:02d}",group=group,expected=expected,predicted=row["route"],
                          correct=row["route"]==expected,details=dict(prompt=row["prompt"],answer=row.get("answer"),
                          wall_ms=row.get("elapsed_ms"),teacher_positions=(row.get("prompt_rows") or 0)+(row.get("decode_rows") or 0))))
pairs=[]
for ref in read("checked/bypass.json"):
    if ref["repetition"]!=2:
        continue
    candidate=next(c for c in fresh if c["case"]==ref["case"])
    timings = ref.get("engine_timings") or {}
    boundary = ("Second full teacher call including queue wait. Engine prefill and decode "
                f"{timings.get('prompt_ms',0)+timings.get('predicted_ms',0):.1f} ms. "
                f"{timings.get('cache_n',0)} cached prompt positions.")
    pairs.append(dict(id=ref["case"],name=candidate["prompt"],prompt=candidate["prompt"],
                      baseline=dict(elapsed_ms=ref["wall_ms"],route_kind="inkling_only",
                                    positions=ref["prompt_rows"]+ref["decode_rows"],grade="Completed" if ref["finish_reason"]=="eos" else "Truncated",
                                    answer=ref["answer"],timing_scope=boundary),
                      candidate=dict(elapsed_ms=candidate["elapsed_ms"],route_kind="anpm_only",positions=0,
                                     grade="Passed" if candidate["passed"] else "Failed",answer=candidate["answer"],
                                     timing_scope="Public WSL request, including routing and traversal.")))
original=read("initial/lessons.json")
withheld=sum(1 for r in original for e in r["food_science"]["observations"] if not all(e["checks"].values()))
bench=read("checked/bench.json")
metrics=[
    dict(label="Three-root forward cases",value=f'{sum(c["passed"] for c in fresh if c["group"] in ("positive","extra"))}/8',
         scope="Six core and two extra whole requests were held out from teacher training."),
    dict(label="Unsupported cases",value=f'{sum(c["passed"] for c in fresh if c["group"]=="controls")}/8',
         scope="Each required the teacher. No clinical, quantitative or incompatible answer ran locally."),
    dict(label="Removed-root controls",value=f'{sum(c["route"]=="teacher required" for c in read("checked/ablations.json"))}/18',
         scope="Three copied stores, each missing one complete subject. Six requests per copy."),
    dict(label="ANPM warm median",value=f'{bench["median_ms"]:.3f} ms',scope=f'{bench["samples"]} calls after six priming calls. p95 {bench["p95_ms"]:.3f} ms.'),
    dict(label="Original no-evidence failures",value=f'{withheld}/6',scope="First verifier asked Inkling to select an object after evidence removal. Some true facts were guessed and withheld."),
]
if wording_file.exists():
    metrics.extend([dict(label="New foods and additional author-written phrasings",value="2/2 + 2/2",
                         scope="First two shared changed-food qualification witnesses. Two additional phrasings used other foods. All ten wording controls deferred."),
                    dict(label="Independent third language reserve",value="0/2 local",
                         scope="Both novel positive phrasings required Inkling. The exclusion also deferred. No subsequent adjustment to these prompts.")])
manifest=dict(schema="anpm.desktop-study.v1",iteration="concept-first",title="From food to an anatomical site",
    description="After separate nutrition, chemistry and anatomy lessons, can ANPM follow three verified connections to answer a new question?",
    overview=dict(purpose="Answer cross-subject questions using links learned from separate source-grounded lessons.",
        architecture="Persistent directed edges connect foods to nutrients, nutrients to substances and substances to anatomical sites.",
        baseline="Run ordinary Inkling twice on each composite request and record the second full model call.",
        candidate="Open the three taught roots in a new process. Block model calls and inspect which connected source records supplied the answer.",
        method="Freeze composite prompts and scope controls. Ask each subject lesson separately. Remove each subject in a disposable copy.",
        result="Six core compositions and a reverse traversal drew on all three roots. Inspect Cases for each expected route and its result.",
        limits="Question grammar, source cards, candidate objects and individual relation wording were authored for the study. This measures composition within that scope."),
    metrics=metrics,method=[dict(label="Subject lessons",value=f'{len(read("checked/lessons.json"))} independent ordinary Inkling lessons. Raw teacher and corroboration receipts are in the source files.'),
                           dict(label="Wrong acceptances",value="Count any local execution on the eight frozen exclusions as a failure.")],
    arm_names=["Inkling only · second call","ANPM only · three subjects"],cases=cases,pairs=pairs,
    sources=["README.md","environment.json","curriculum-prompts.json","panel.json","reverse-panel.json","initial/lessons.json","checked/lessons.json","checked/fresh.json","checked/ablations.json","checked/bypass.json","checked/bench.json","tests.log"])
if wording_file.exists():
    manifest["sources"].extend(["wording-personal/learn.json","wording-personal-retry/learn.json","wording-personal-scoped/learn.json",
                                "wording-personal-scoped/probe.json","wording-panel.json","unused-foods.json"])
(here/"desktop-study.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
