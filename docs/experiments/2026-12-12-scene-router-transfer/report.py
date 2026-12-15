"""Publish measured scene-routing comparisons and paired images into the desktop reader."""
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "2026-12-12-scene-pathways"
ORIGINAL_NAMES = {"cold":"First studio request", "repeat":"Exact repeat", "ring-green":"Green ring",
                  "sphere-red":"Red sphere", "both-violet-yellow":"Violet ring and yellow sphere",
                  "reworded":"Reworded green ring", "ambiguous":"Ambiguous ring color", "layout":"Different layout"}


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def metric(label, value, scope):
    return {"label":label, "value":value, "scope":scope}


def measured(folder, passed):
    inf = read(folder / "inference.json")
    rendered = read(folder / "renderer.json") if (folder / "renderer.json").is_file() else {}
    learning = read(folder / "learning.json") if (folder / "learning.json").is_file() else {}
    arm = dict(route=inf["route"], elapsed_ms=inf["wall_ms"], positions=inf["prompt_positions"] + inf["decode_positions"],
               grade="Pass" if passed else "Missed", timing_scope="Scene inference or deferral; renderer and subsequent qualification timed separately.")
    if rendered:
        assert (folder / "scene.png").is_file() and rendered["ok"]
        answer = f"Rendered {rendered['width']} × {rendered['height']} PNG. Renderer wall time {rendered['sandbox']['wall_ms']:,.2f} ms."
        if learning:
            answer += f" Candidate {learning['decision']}. Qualification took {learning['elapsed_ms']:,.2f} ms."
    else:
        assert not (folder / "scene.png").is_file() and inf["status"] == "deferred"
        answer = "Teacher disabled. ANPM deferred and produced no image."
    return arm, dict(route=inf["route"], answer=answer, request_id=inf["request_id"],
                     prompt_and_decode_positions=[inf["prompt_positions"],inf["decode_positions"]],
                     inference_ms=inf["wall_ms"], rendering_ms=rendered.get("sandbox",{}).get("wall_ms"),
                     qualification_ms=learning.get("elapsed_ms"), learning=learning.get("decision"),
                     binding=(inf.get("scene") or {}).get("binding_evidence"),
                     graph=(inf.get("scene") or {}).get("graph_id"))


def asset(arm, name, source):
    target = HERE / "assets" / arm / (name+".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_bytes() != source.read_bytes():
        shutil.copyfile(source, target)
    assert hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(source.read_bytes()).digest()


def publish():
    old = {r["id"]:r for r in read(PRIOR/"evaluation.json")["rows"]}
    new = read(HERE/"evaluation.json")["rows"]
    fresh = read(HERE/"heldout/results.json")
    graded = {arm: {r["case"]:r for r in read(HERE/f"heldout/{arm}/verified.json")["rows"]}
              for arm in ("before","after")}
    pilot = read(HERE/"teacher-pilot/evaluation.json")
    offline_teacher = read(HERE/"teacher-pilot/teacher.json")
    costs = read(HERE/"binding-cost.json")["cases"]
    reasons = {r["id"]:r for r in read(HERE/"heldout/misses.json")}
    cases, pairs = [], []
    def compare(key, title, group, prompt, expected, left, right, old_grade, new_grade, extra):
        a, first = measured(left, old_grade)
        b, second = measured(right, new_grade)
        details = dict(case_id=key, prompt=prompt, first_answer=first["answer"], second_answer=second["answer"],
                       old_request=first, new_request=second, **extra)
        outcome = ("Correct deferral" if expected == "defer" else "Rendered as requested") if new_grade else "Missed supported request"
        cases.append(dict(name=key, title=title, group=group, expected=expected, predicted=b["route"], correct=new_grade,
                          outcome=outcome, details=details))
        pairs.append(dict(id=key, name=title, prompt=prompt, baseline=a, candidate=b))
    for current in new:
        key = current["id"]
        previous = old[key]
        assert previous["prompt"] == current["prompt"]
        compare(key, ORIGINAL_NAMES[key], "Original eight", current["prompt"], current["expected"],
                PRIOR/"runs"/key, HERE/"runs"/key, previous["passed"], current["passed"],
                {"pixel_checks":current.get("pixels"), "original_receipt":f"../{PRIOR.name}/runs/{key}/inference.json",
                 "current_receipt":f"runs/{key}/inference.json"})
    for current in fresh["cases"]:
        key = current["id"]
        a, b = (graded[arm][key] for arm in ("before","after"))
        assert b["passed"] == current["passed"]
        compare(key, f"{key} · {current['probe']}", "Fresh 18", current["prompt"], current["expected"],
                HERE/"heldout/before"/key, HERE/"heldout/after"/key, a["passed"], b["passed"],
                {"pixel_checks":b.get("pixels"), "changed_pixels":current["changed_pixels"],
                 "reason_for_miss":reasons.get(key), "original_receipt":f"heldout/before/{key}/inference.json",
                 "current_receipt":f"heldout/after/{key}/inference.json"})
    for row in pilot["heldout"]:
        raw, checked = row["nominated_only"], row["verified_rule"]
        grade = checked["grade"]
        cases.append(dict(name="pilot-"+row["case"], title=row["case"].replace("-"," "), group="Offline relation pilot",
                          expected="Defer" if row["oracle"] is None else row["oracle"], predicted=grade.replace("_"," "),
                          correct=grade in ("correct_defer","correct_bound"), outcome=grade.replace("_"," ").capitalize(),
                          details=dict(prompt=row["prompt"], initial_binding=row["existing_binder"], proposed=raw,
                                       after_guard=checked, source="teacher-pilot/evaluation.json")))
    teacher_png = HERE / "runs/cold/scene.png"
    for name, earlier, final in (
        ("01 - Reworded green ring", PRIOR/"runs/reworded", HERE/"runs/reworded"),
        ("02 - Violet ring and yellow sphere", PRIOR/"runs/both-violet-yellow", HERE/"runs/both-violet-yellow"),
        ("03 - New red ring and green sphere", HERE/"heldout/before/p1", HERE/"heldout/after/p1"),
        ("04 - Reordered lighting request", HERE/"heldout/before/p6", HERE/"heldout/after/p6")):
        asset("teacher", name, teacher_png)
        if (earlier/"scene.png").is_file():
            asset("before",name,earlier/"scene.png")
        else:
            assert read(earlier/"inference.json")["status"] == "deferred"
            assert not (HERE/"assets/before"/(name+".png")).exists()
        asset("after", name, final/"scene.png")
    def view(label, left, caption):
        return dict(label=label,arms=[dict(directory=left,label=caption),dict(directory="after",label="Current ANPM output")])
    write(HERE/"assets/views.json",[view("Teacher scene and requested edit","teacher","Original teacher studio"),
                                   view("Earlier router and current router","before","Earlier ANPM output")])
    before, after = fresh["before"], fresh["after"]
    original_score = f"{sum(r['passed'] for r in old.values())}/{len(old)} → {sum(r['passed'] for r in new)}/{len(new)}"
    fresh_score = f"{before['correct_images_from_original']}/{before['positive_expected']} → {after['correct_images_from_original']}/{after['positive_expected']}"
    guard = pilot["metrics"]["verified_rule"]
    pure = pilot["metrics"]["nominated_only"]
    q = pairs[next(i for i,r in enumerate(pairs) if r["id"] == "reworded")]
    render_ms = read(HERE/"runs/reworded/renderer.json")["sandbox"]["wall_ms"]
    overview = dict(purpose="Can new wording reach the original scene graph while changes in layout, lighting or meaning still defer?",
        architecture="The router first checks the admitted color template. On a miss it compares named objects, their directed positions, sizes, viewing angle and lighting. The renderer independently executes the selected graph.",
        baseline="The prior production router matched the stored wording and its color slots. We retained its original eight receipts and ran it on the frozen fresh panel.",
        candidate="Use the typed constraint comparison against one original studio graph. Only a compatible scene can emit a new module for the renderer.",
        method="The original panel includes a teacher-first acquisition and seven memory probes. All 18 fresh requests used a recovered graph with Inkling disabled. The separate cone-and-cube pilot studied teacher-supplied relation labels offline.",
        result=f"Original panel {original_score}. On new supported prompts, the local-image score rose from {before['correct_images_from_original']}/6 to {after['correct_images_from_original']}/6. All 12 changed or ambiguous requests deferred.",
        limits="The original missed paraphrase informed development. Only the fresh panel tests unseen wording. Pixel checks cover this fixed studio. The offline pilot was never installed in the production route.")
    metrics = [
        metric("Original panel, all checks",original_score,"Includes one real cold teacher run per iteration, five expected local requests, and two expected deferrals."),
        metric("Fresh correct images",fresh_score,"Six supported prompts. Each success used the original graph and passed the pixel checks."),
        metric("Fresh correct deferrals",f"{after['negative_properly_deferred']}/{after['negative_expected']}",f"{after['wrong_local_acceptances']} wrong local acceptances and {after['unintended_teacher_positions']} unintended teacher positions."),
        metric("Fresh routes and images together",f"{before['correct_routes_and_outputs']}/18 → {after['correct_routes_and_outputs']}/18","Three supported prompts still missed. Cases lists the first point at which each was rejected."),
        metric("Original rewording",f"{q['baseline']['elapsed_ms']:.2f} ms defer → {q['candidate']['elapsed_ms']:.2f} ms local",
               f"Request routing and scene-module generation. The independent current render took another {render_ms:,.2f} ms."),
        metric("Exact binding CPU time",f"{costs['repeat']['median_batch_us']['lexical_only']:.2f} / {costs['repeat']['median_batch_us']['public_with_evidence']:.2f} µs","Earlier lexical function / current public binder. Medians across 31 interleaved batches, 150 calls per batch; excludes renderer and storage."),
        metric("Offline pilot, supported bindings",f"{pilot['metrics']['existing_binder']['correct_bound']}/10 → {guard['correct_bound']}/10","Separate cone-and-cube fixture with an independent oracle. The first score uses the original binder, the second adds verified teacher relation labels."),
        metric("Offline pilot, wrong acceptances",f"{pure['false_accept']} proposed → {guard['false_accept']} verified","Twelve unsupported examples. This measures relation binding only; no PNGs or production admissions were generated."),
        metric("Offline teacher batch",f"{pilot['prompt_positions']} + {pilot['decode_positions']} positions",
               f"One real Inkling call labeled {len(pilot['training'])} examples in {offline_teacher['elapsed_ms']:,.2f} ms. The 22 evaluation requests made no model calls.")]
    sources=["evaluation.json","before-routing.json","after-routing.json","binding-cost.json",
             "heldout/README.md","heldout/results.json","heldout/misses.json","heldout/before/verified.json",
             "heldout/after/verified.json","teacher-pilot/README.md","teacher-pilot/evaluation.json",
             "teacher-pilot/teacher.json","runs/reworded/inference.json","runs/reworded/renderer.json",
             "runs/cold/learning.json","production.sha256","report.py"]
    if (HERE/"README.md").is_file(): sources.insert(0,"README.md")
    report=dict(schema="anpm.desktop-study.v1",iteration="scene-router",title="Can different wording select the same scene?",
                description="Compare the original eight prompts and 18 new requests, then inspect a separate offline teacher experiment.",
                arm_names=["Earlier wording and color template","Current scene constraint router"], overview=overview,
                metrics=metrics, cases=cases, pairs=pairs, sources=sources, method=[
                    dict(label="Original eight",value="Read the prior and current inference and renderer receipts for every prompt. Score the expected route, original graph identity, localized RGB changes and proper deferral."),
                    dict(label="Fresh 18",value="A separate evaluator froze six positive and twelve negative requests before scoring. Both stages used copies of the same admitted graph. Fresh checks required the original graph, qualifying pixel masks and zero teacher positions."),
                    dict(label="Paired timings",value="Columns show the measured inference or deferral interval. Renderer times and any later cold qualification times appear in each Case. Different sessions and one observation per prompt limit speed comparisons."),
                    dict(label="Assets",value="Teacher scene and requested edit places the original teacher PNG beside the current output. Earlier router and current router pairs outputs for the same request. An empty earlier pane means that request deferred."),
                    dict(label="Offline pilot",value="Inkling labeled whether the first named object lay left, right, or outside the supported relation. Evaluate candidate bindings on 22 frozen prompts with an independent oracle. Verify argument order, compatible colors and attested wording before accepting a rule.")])
    write(HERE/"desktop-study.json", report)
    return report


if __name__ == "__main__":
    s=publish()
    print(f"{len(s['pairs'])} production timing pairs, {len(s['cases'])} case records, {len(s['metrics'])} measurements")
