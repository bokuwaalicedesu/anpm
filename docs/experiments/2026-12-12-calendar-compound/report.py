from pathlib import Path
import json
HERE = Path(__file__).resolve().parent
load=lambda p: json.loads((HERE/p).read_text())
panel=load("panel.json")
before,after=load("before.json"),load("after.json")
rows=[]
for case,b,a in zip(panel["cases"],before,after):
    assert case["id"]==b["case"]==a["case"]
    rows.append(dict(name=case["id"],group="Frozen matrix",expected=case["route"],predicted=a["observed"],
                     correct=a["route_matches"] and a["answer_matches"] is not False,
                     details={"Prompt":case["prompt"], "Checkpoints at start":len(case["seed"]),
                              "Before":b["observed"], "Before request ms":round(b["elapsed_ms"],3),
                              "After request ms":round(a["elapsed_ms"],3), "Answer":a["answer"],
                              "Prompt and decode positions":[a["prompt_rows"],a["decode_rows"]],
                              "Teacher received":a["forwarded_prompts"],"End checkpoints":a["checkpoints_after"],
                              "Independent answer check":a["answer_matches"]}))
overview=dict(purpose="Can two independently learned relative-date pathways answer one compound request under the same clock?",
 architecture="A clause planner binds independent relative-day questions and re-enters calendar execution for each. Misses teach one clause.",
 baseline="Reconstructed immediately preceding public client, same frozen single-question router and personal seed graphs.",
 candidate="Revised public client on the same inputs, clocks, model and initial pathways.",
 method="Run ten frozen cases after the original screenshot smoke. Compare routes, order, exact dates, forwarded teacher inputs and checkpoint growth.",
 result="Routing passed 6 of 10 before and 10 of 10 after. All seven determinate answers passed after. One partial hit taught only tomorrow.",
 limits="Single samples. Some fallback calls exhausted the 256-token budget. The three negative controls grade deferral only.")
result={"schema":"anpm.desktop-study.v1","iteration":"desktop-learning","title":"Two calendar questions on one clock",
        "description":"Why today and tomorrow previously fell back, and what ANPM now learns from a partial request.",
        "overview":overview,"metrics":[{"label":"Expected routing before and after","value":"6/10 → 10/10","scope":"Ten fixed cases, with specified initial pathways"},
        {"label":"Partially learned request","value":"1 → 2 pathways","scope":"Only tomorrow was sent to Inkling; reopening used zero model positions."}],
        "cases":rows,"method":[{"label":"Historical evidence","value":"Two real desktop queries at 22:51 JST on December 12."},
        {"label":"Frozen clock","value":panel["instant"]}],"sources":["README.md","panel.json","panel.sha256","harness-before.sha256","personal.json","before.json","after.json","experiment.py","unit-tests.log"]}
(HERE/"desktop-study.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
