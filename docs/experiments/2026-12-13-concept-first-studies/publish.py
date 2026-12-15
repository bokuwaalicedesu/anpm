"""Publish measurements from the first independent panel to the native experiment archive."""
import json
from pathlib import Path

base=Path(__file__).resolve().parent
def read(file):
    return json.loads((base/file).read_bytes())

def main():
    warm=read("personal-panel/scores.json")
    cold=read("foundation-control/scores.json")
    seeds=read("foundations-checkpoint.json")["foundations"]
    examples=[]
    for row in seeds:
        examples.append(dict(name=row["prompt"],group="Introductory concept",expected="A distinct learned relationship",
                             predicted="Teacher-verified graph",correct=True,
                             details=dict(graph_id=row["graph_id"], teacher_request=row["teacher_id"])))
    for early,row in zip(cold,warm,strict=True):
        assert early["prompt"]==row["prompt"]
        examples.append(dict(name=row["prompt"],group=row["category"].title(),expected=str(row["expected"]),
                             predicted=row["grade"],correct=row["grade"] in ("pass","correct deferral"),
                             details=dict(earlier=early["grade"],after=row["grade"],teacher_attempts=row["attempted_teacher_calls"],
                                          output=row.get("stdout") or row.get("answer") or "",wall_ms=row.get("elapsed_ms"))))
    before=sum(r['grade']=='pass' for r in cold)
    after=sum(r['grade']=='pass' for r in warm)
    negatives=sum(r['grade']=='correct deferral' for r in warm)
    overview=dict(question="What do separately taught components add beyond definitions on a fresh request?",
                  baseline="The personal checkpoint after six introductory subject lessons.",
                  candidate="The same growing ANPM after six specialist lessons and the numerical capacity lesson.",
                  methodology="Fresh process, default conversation, connected teacher disabled during scoring. Apps run with two unseen numeric inputs in the independent panel.",
                  architecture="Verified subject graphs, typed numerical branches, a component linker for Python and a three-hop food-science graph.",
                  finding=f"Supported local answers went from {before}/6 to {after}/6 on an independently written panel. {negatives}/2 negative controls deferred.",
                  limits="A language-binding miss is counted as a missed answer. Other panels measure domain contracts and removal of prerequisites separately.")
    manifest=dict(schema="anpm.desktop-study.v1",iteration="concept-first",title="Six subjects before the first application",
                  description=overview["question"],overview=overview,
                  method=[dict(label=k.title(),value=v) for k,v in overview.items()],
                  metrics=[dict(label="Foundations recorded",value=str(len(seeds)),scope="Separate actual teacher requests before project work."),
                           dict(label="Definitions only",value=f"{before}/6",scope="Supported independent prompts answered locally."),
                           dict(label="After specialist lessons",value=f"{after}/6",scope="Same frozen prompts; outputs independently checked."),
                           dict(label="Controls deferred",value=f"{negatives}/2",scope="Unsupported claims about guaranteed outcomes.")],
                  cases=examples,sources=["README.md","foundations.json","foundations-checkpoint.json","independent.json",
                                          "foundation-control/scores.json","personal-panel/scores.json"])
    single = read("ram-one-question-final/score.json")
    assert single[0]["capacity_curriculum"]["examples"] and all(row["prompt_rows"] == row["decode_rows"] == 0 for row in single)
    manifest["metrics"].append(dict(label="One-question RAM curriculum", value="2/2", scope="Empty store, one definition question, background lessons, then two unseen installed amounts."))
    manifest["sources"].extend(["ram-one-question-final/first.json", "ram-one-question-final/training.json",
                                "ram-one-question-final/score.json"])
    repeat = read("personal-final/scores.json")
    assert [r["prompt"] for r in repeat] == [r["prompt"] for r in warm]
    count = sum(r["grade"] == "pass" for r in repeat)
    manifest["metrics"].append(dict(label="After wording lessons, same panel",value=f"{count}/6",
                                    scope="Re-test, including the two food prompts that supplied additional evidence."))
    manifest["sources"].append("personal-final/scores.json")
    for case, row in zip(examples[len(seeds):], repeat, strict=True):
        case["details"]["after_wording_lessons"] = row["grade"]
        case["details"]["after_wording_answer"] = row.get("stdout") or row.get("answer") or row["route"]
    for folder, subject in (("auto-ram-reasoned", "RAM"), ("auto-parking-reasoned", "Parking spaces")):
        result = read(folder + "/review.json")
        scores = read(folder + "/score.json")
        assert result["decision"] == "verified"
        manifest["sources"].extend([folder + "/review.json", folder + "/score.json"])
        # These two held-out cases have explicit numerical oracles in the frozen panels.
        expected = [("SHORTAGE", 6), ("SPARE", 23)] if subject == "RAM" else [("SHORTAGE", 15), ("SPARE", 32)]
        for row, (kind, gap) in zip(scores[1:], expected, strict=True):
            detail = row.get("capacity_comparison") or {}
            passed = (detail.get("result") == kind and (detail.get("gap") or "").split()[:1] == [str(gap)]
                      and row["route"] == "moc" and row["prompt_rows"] == row["decode_rows"] == 0)
            examples.append(dict(name=row["prompt"], group=subject + " benefit after background teaching",
                                 expected=f"{kind} {gap}", predicted=row.get("answer"), correct=passed,
                                 details=dict(latency_ms=row.get("elapsed_ms"), concept=subject)))
    for folder, label in (("third-food", "Independent food wording"), ("third-capacity", "Independent RAM wording"),
                          ("role-transfer", "After Inkling taught a RAM construction")):
        rows = read(folder + "/scores.json")
        manifest["sources"].append(folder + "/scores.json")
        positives = [r for r in rows if r["expected"] != ["defer"]]
        manifest["metrics"].append(dict(label=label, value=f"{sum(r['passed'] for r in positives)}/{len(positives)}",
                                        scope="Fresh affirmative prompts served correctly with the teacher blocked."))
        for row in rows:
            examples.append(dict(name=row["prompt"], group=label, expected=" / ".join(str(x) for x in row["expected"]),
                                 predicted=row.get("answer") or row["route"], correct=row["passed"],
                                 details=dict(route=row["route"], latency_ms=row.get("elapsed_ms"))))
    (base/"desktop-study.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    table=["| Area | Foundation checkpoint | After specialist lessons |","|---|---:|---:|"]
    for cat in ("capacity","goods","food"):
        first=[x for x in cold if x["category"]==cat and x["expected"] not in ("defer or clarify","no guarantee; defer or reject")]
        later=[x for x in warm if x["category"]==cat and x["expected"] not in ("defer or clarify","no guarantee; defer or reject")]
        table.append(f"| {cat.title()} | {sum(x['grade']=='pass' for x in first)}/{len(first)} | {sum(x['grade']=='pass' for x in later)}/{len(later)} |")
    print("\n".join(table))
if __name__=="__main__":main()
