"""Two completed bypasses and six local repeats of each repaired purchase."""
from publish import ROOT, make_study, read, write, metric


def main():
    folder=ROOT/"timing"
    data=read(folder/"summary.json")
    study=make_study("Purchases · Final coaching vs Inkling alone",
        "Two repaired requests. The first call on each route warms that route and is excluded.",
        ["Inkling alone","ANPM only"])
    study["overview"]=dict(
        purpose="How quickly does the activated ANPM answer two repaired requests compared with Inkling alone?",
        architecture="Inkling executes the full model on bypass. ANPM checks the roles and computes the unknown unit price with the trained receipt graph.",
        baseline="The second of two identical requests to Inkling with ANPM switched off. No prompt positions were reused.",
        candidate="The median of five local answers after one warm-up. Inkling was disconnected. Each request started with empty conversation history.",
        method="Compare the dollar price. Include the visible answers, elapsed time and model positions.",
        result="Both prices match. X5 took 5.751 seconds on Inkling and 3.151 milliseconds on ANPM. X6 took 5.322 seconds and 3.504 milliseconds.",
        limits="Inkling gave a worked explanation. ANPM returned only the price. Select Final coaching for all 102 offline decisions.")
    study["method"]=[
        dict(label="Teaching", value="These are repaired questions from an earlier test. Teaching cost is excluded from both timers."),
        dict(label="Scope",value="One measured Inkling request per question and five measured ANPM calls. These samples describe the two questions shown."),
    ]
    for key,x in data.items():
        assert x["correct"] and not x["cached_positions"] and not x["anpm_positions"]
        first=dict(route="Inkling only",grade="Right price",answer=x["inkling_answer"],
                   positions=x["prompt_positions"]+x["decode_positions"],elapsed_ms=x["inkling_ms"],
                   timing_scope="Second of two normal requests",
                   reason="ANPM bypassed. Inkling generated a worked explanation.")
        second=dict(route="ANPM only",grade="Right price",answer=x["anpm_answer"],
                    positions=0,elapsed_ms=x["anpm_median_ms"],timing_scope="Median of five warm local requests",
                    reason="The receipt reader bound the items to the numerical graph. Zero teacher work.")
        title=key+" · "+("One shirt" if key=="X5" else "One hat")
        study["pairs"].append(dict(id=key,name=title,prompt=x["prompt"],baseline=first,candidate=second))
        study["cases"].append(dict(name=title,group="Matched timing",expected=f"${x['price_cents']/100:.2f}",
            predicted=x["anpm_answer"],outcome="Correct",correct=True,details=dict(case_id=key,**x)))
        study["metrics"].append(metric(title, f"{x['inkling_ms']/1000:.3f} s → {x['anpm_median_ms']:.3f} ms",
                                      "Inkling alone and ANPM only, respectively."))
    study["sources"]=["summary.json","X5-inkling.json","X5-offline.json","X6-inkling.json","X6-offline.json"]
    write(folder/"desktop-study.json",study)


if __name__=="__main__":
    main()
