"""Small study index linking independent questions to their before/after evidence."""
from publish import D, HERE, report, read, write, metric


def build():
    folder = D / "overview"
    folder.mkdir(exist_ok=True)
    study = report("Overview · From unfamiliar wording to an operation",
        "How much more can ANPM answer without Inkling?", ["Earlier pass", "Later pass"])
    study["overview"] = dict(layout="coverage",
        purpose="Which new questions could ANPM answer on its own, and which ones needed extra teaching?",
        architecture="ANPM recognizes the question, binds roles or quantities, and calls a shared operation. The examiner checks the returned name or value.",
        method="Each row compares the same questions. Before and After count verified offline answers. The last column counts cases where ANPM correctly withheld an answer.",
        limits="Each cohort has its own denominator.")
    study["method"] = [
        dict(label="New questions", value="The evaluator kept the questions and their answers out of the lessons until their first test."),
        dict(label="Repeat", value="A repeat may benefit from teaching on the actual missed questions. Read the separate first-contact row."),
        dict(label="Time", value="To compare the two engines on a question both can answer, choose Text questions · Inkling versus ANPM."),
        dict(label="Errors", value="The substitution study preserves eight initial wrong acceptances on deliberately malformed sentences and the corrective test."),
    ]
    def add(folder, name, group, a, b, protected, explain):
        source=(D/folder/"desktop-study.json")
        if not source.exists():
            return
        target = read(source)["title"]
        study["cases"].append(dict(name=name,group=group,expected=a,predicted=b,correct=None,outcome=b,route_explanation=explain,
                details=dict(before=a,after=b,protected=protected,study=target,source=str(source.relative_to(D)))))
    for s, label, group, old, new, target, explanation in [
        ("first", "People · first 12", "Learn two topics", "before", "taught", "",
         "Inkling taught file handoffs and sporting outcomes. The first reader missed seven questions because the requested role or event wording was unfamiliar."),
        ("first", "People · repeat of the 12", "Teach the seven misses", "taught", "coached", "coaching",
         "The seven missed questions supplied extra lessons after scoring. Nine readers now call the same one-byte selection table."),
        ("last", "People · four new questions", "Before and after both lessons", "before", "coached", "reserve",
         "Only one new question passed on first contact. It used the original reader’s substitution of ‘gave’ for ‘handed’."),
        ("last", "People · repeat of the four", "Recheck two original proposals", "coached", "isolated", "recheck",
         "Individual checks recovered two more events. The corrected lesson package was installed after the four questions had been opened."),
        ("verbal", "People · six more questions", "Recheck the same proposals", "coached", "isolated", "verbal",
         "Both readers answered the same four questions. Repackaging an earlier module changed no score on this set."),
    ]:
        def text_stage(mode):
            return read(HERE/s/(mode+".grades.json"))["summary"]
        x, y = text_stage(old), text_stage(new)
        add(target,label,group,f"{x['verified']}/{x['eligible']}",f"{y['verified']}/{y['eligible']}",
            f"{y['declined']}/{y['controls']}",explanation)

    add("comparison","Height · new topic", "Automatic lesson from empty","0/6","4/6","6/6",
        "Inkling supplied the examples, including contrary comparisons. The usual teaching worker admitted a separate height reader.")
    add("height-audit","Height · additional scope checks", "Require the right comparison","24/24","24/24","12/84 to 84/84",
        "The initial reader gave names for 72 unsupported questions. It confused size with height and accepted grammatical errors. A stricter check preserved all 24 good answers.")
    for s, label, group, old, new, target in [
        ("distance", "Travel · four new questions", "Learn two calculations", "before", "after", "distance"),
        ("distance", "Travel · repeat of the four", "Teach the four misses", "after", "coached", "distance-repair"),
        ("distance-combine","Travel · recombine familiar parts","Link descriptions and questions","before","linked","distance-linked"),
        ("distance-last", "Travel · four more questions", "Try the coached reader", "before", "coached", "distance-transfer"),
    ]:
        x, y = [read(HERE/s/(key+".grades.json"))[:8] for key in (old, new)]
        def tally(r, eligible):
            part=[c for c in r if (c["question"]["expected"] is not None)==eligible]
            return f"{sum(c['correct'] for c in part)}/{len(part)}"
        add(target,label,group,tally(x,True),tally(y,True),tally(y,False),
            "A verified distance requires three source quantities and the right order of arithmetic. The public source and its variant have separate scores.")
    for name, base, label in [
        ("public", "Public stream · 16 changed prompts", "Ordinary automatic review"),
    ]:
        summary=read(D/"public/measured.json")["summary"]
        assert summary["sources"]==16
        add(name,base,label,"0/16","0/16","8/8",
            "All 16 original prompts received Inkling answers. The original questions and the changed prompts each scored 0/16 offline immediately after their ordinary reviews.")

    add("public", "Public stream · 16 originals", "After more focused teaching","0/16","1/16","8/8",
        "Only question 194 received a local answer after the travel study. All 16 paired changes still needed Inkling. See the Measurements tab in this study.")
    study["metrics"]=[
        metric("Independent sets","12, then 4, then 6","Do not combine first-time language tests with their coached repeats."),
        metric("Warm route timing","6 matched questions","See Text questions · Inkling versus ANPM for individual prompts, route times and generated positions."),
    ]
    for name, filename in (("Text readers","memory.json"),("Height reader","comparison/memory.json"),("Travel combination","public/induction/factoring/live/activation.json")):
        sizes=read(D/filename)
        a,b=(sizes[k].get("resident_bytes", sizes[k].get("resident_python_pathway_store_bytes")) for k in ("before","after"))
        study["metrics"].append(metric(name+" · retained memory", f"{a:,} B → {b:,} B",
            "Reopened pathway-store memory between snapshots. The desktop and teacher are measured separately. Concurrent pathway additions can affect a whole-store comparison."))
    study["metrics"].append(metric("Public stream + extra teaching", "201 calls · 75,280 positions", "Includes additional motion and other numerical lessons."))
    study["metrics"].append(metric("Height lesson and follow-up", "30 calls · 12,446 positions", "29 calls through admission. One more call proposed related questions."))
    write(folder/"comparisons.json",study["cases"])
    study["sources"]=["comparisons.json"]
    write(folder/"desktop-study.json",study)


if __name__=="__main__":
    build()
