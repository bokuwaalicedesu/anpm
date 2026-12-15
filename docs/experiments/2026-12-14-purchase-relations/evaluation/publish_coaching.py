"""Display the post-exam repair separately from the first independent result."""
from publish import HERE, ROOT, COHORTS, blank_study, metric, offline_arm, read, score, summarize, write

NAMES = {"unseen": "Opened exam", "reserve": "Previous misses", "fresh": "Earlier eight", "historical": "Original four", "recombine": "Developer probe"}


def main():
    study = blank_study("After the exam · What did the two misses teach ANPM?",
                        "The teacher saw both missed questions after the exam. Compare the frozen first opening with the retest.",
                        ["Sealed reader", "After coaching"])
    stages = ["final", "taught", "coached"]
    totals = {}
    selected = read(ROOT/"recovery"/"inputs.json")
    focus = {key: read(ROOT/"recovery"/key/"summary.json") for key in selected}
    for cohort in ("recombine", *COHORTS):
        folder = HERE / cohort
        saved = "verified" if cohort == "recombine" else "grades"
        rooms = {step: read(folder/f"{step}.{saved}.json") if cohort == "recombine" else score(cohort, step)
                 for step in stages}
        totals[cohort] = {step: dict(prices=summarize(rows, True), controls=summarize(rows, False))
                          for step, rows in rooms.items()}
        cases = read(folder/"panel.json")
        for c, first, interim, taught in zip(cases, *rooms.values(), strict=True):
            identifier = first["id"]
            group = "Newly coached after exam" if identifier in focus else NAMES[cohort]
            if not taught["eligible"]:
                group += " · changed condition"
            final = offline_arm(taught, c)
            method = {}
            if identifier in focus:
                summary = focus[identifier]
                if identifier == "U05":
                    change = ("Inkling identified the buyer. The first compiler discarded the two-word name "
                              "without an article. Rebuilding from the same evidence preserved the name.")
                else:
                    change = "The first teacher lesson supplied the missing purchase wording."
                final["reason"] = change + " " + final["reason"]
                method = dict(original_coaching_seconds=summary["wall_s"], teacher_source=summary["source_id"],
                              first_qualification=summary["qualification"]["decision"])
            title = identifier + " · " + group
            study["pairs"].append(dict(id=identifier,name=title,prompt=c["prompt"],
                                       baseline=offline_arm(first,c), candidate=final))
            study["cases"].append(dict(name=title, group=group, expected=c["criterion"],
                                  predicted=taught["answer"] or "Needs Inkling", correct=taught["correct"], outcome=taught["grade"],
                                  route_explanation=final["reason"], details=dict(
                                      case_id=identifier, prompt=c["prompt"], sealed=first["grade"],
                                      first_coaching_attempt=interim["grade"], rebuilt=taught["grade"],
                                      teacher_activity=method, expected_inputs=taught["expected_ports"],
                                      observed_inputs=taught["observed_ports"])))
        for step in stages:
            study["sources"].extend([f"{cohort}/{step}.json", f"{cohort}/{step}.{saved}.json"])
        results = totals[cohort]
        measured = " → ".join(str(results[step]["prices"]["correct"]) for step in stages)
        count = results["final"]["prices"]["cases"]
        study["metrics"].append(metric(NAMES[cohort]+" · confirmed prices", measured + f" of {count}",
            "Sealed result, first post-exam coaching, then the rebuilt reader on the same questions."))
    study["pairs"].sort(key=lambda r: r["id"] not in focus)
    study["cases"].sort(key=lambda r: r["details"]["case_id"] not in focus)
    prior = sum(totals[g]["coached"]["controls"]["correct"] for g in COHORTS if g!="unseen")
    fresh = totals["unseen"]["coached"]["controls"]["correct"]
    after = totals["unseen"]["coached"]["prices"]["correct"]
    study["metrics"].append(metric("Protective decisions on repeat", f"{prior}/22 + {fresh}/8",
        "Earlier controls and the controls paired with the eight questions from the sealed exam."))
    native = read(ROOT/"recovery"/"incremental-cost.json")
    memory = read(ROOT/"recovery"/"memory.json")
    start, end = (memory[phase]["packed_index_bytes"] for phase in ("before","after"))
    extra = totals["recombine"]["coached"]
    check = extra["controls"]["correct"]
    hits = extra["prices"]["correct"]
    study["metrics"].extend([
        metric("Developer probe controls", f"{check}/6", "Additional changes to scope and item identity."),
        metric("Post-exam teacher work", f"{native['all']['calls']} calls", 
               f"{native['all']['positions']:,} prompt and decode positions for the two coached examples."),
        metric("Packed C++ serving index", f"{start:,} B → {end:,} B",
               f"Includes {end-start:,} new bytes for the promoted generation. Earlier readers are retained."),
    ])
    for key in focus:
        study["metrics"].append(metric(f"{key} · background qualification",
                   f"{focus[key]['wall_s']:.3f} s", "Elapsed time for the first post-exam background qualification."))
    study["overview"] = dict(
        purpose="Does teaching the two missed wordings repair the same questions while preserving the earlier answers and deferrals?",
        architecture="The price calculation is shared. The language reader must preserve the name of the purchaser and the relationship between a per-item charge and the total.",
        baseline="The earlier independent evaluation, completed before either missed question went to Inkling.",
        candidate="After the first coaching pass, the compiler was corrected to preserve a signed buyer phrase. The reader was rebuilt from the same teaching evidence.",
        method="Teach only U05 and U07. Run all 58 requests again. Separately test six developer-written changes and six paired controls. All inference was disconnected.",
        result=f"The first independent result was 6/8. Coaching produced 7/8. After the compiler repair, ANPM answered {after}/8 on the already opened set. {prior+fresh}/30 controls stayed protected. Developer checks rose from 0 to {hits} of 6 with {check}/6 controls protected.",
        limits="The teacher saw these two missed inputs. This experiment measures recovery and regression on the same wording.")
    study["method"] = [
        dict(label="Independent exam", value="The preceding study preserves the original 6/8 and its comparison against the original reader's 2/8."),
        dict(label="Initial coaching", value="Inkling answered U05 and U07. The first rebuilt reader answered U07. U05 still deferred despite its teacher evidence."),
        dict(label="Developer probes", value="Six developer-written requests change the quantities, combine earlier phrasings or rephrase the purchase. The developer wrote them after opening the exam."),
        dict(label="Compiler repair", value="The revised compiler kept a validated multiword buyer without requiring an article. The teaching receipts were reused."),
        dict(label="Retest", value="Each paired time is one disconnected request. Coaching time and time for an Inkling answer are separate."),
    ]
    write(HERE/"coached-scores.json",totals)
    study["sources"].extend(["coached-scores.json", "README.md", "grade.py"])
    write(HERE/"desktop-study.json",study)
    print(study["overview"]["result"])


if __name__=="__main__":
    main()
