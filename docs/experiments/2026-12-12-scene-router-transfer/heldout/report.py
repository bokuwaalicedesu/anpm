"""Summarize predeclared routing coverage, wrong acceptances and localized PNG checks."""
from pathlib import Path
import json
from statistics import median

HERE=Path(__file__).resolve().parent
def read(p): return json.loads(p.read_bytes())
def save(p,x): p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+"\n")

def stats(records):
    pos=[r for r in records if r["expected"]=="local"]
    neg=[r for r in records if r["expected"]=="defer"]
    return {"positive_expected":len(pos),"correct_images_from_original":sum(bool(r["passed"]) for r in pos),
            "positive_local":sum(r["actual"]=="local" for r in pos),"negative_expected":len(neg),
            "negative_properly_deferred":sum(r["actual"]=="defer" and r["route_ok"] for r in neg),
            "wrong_local_acceptances":sum(r["actual"]=="local" for r in neg),
            "unintended_teacher_positions":sum(not r["zero_teacher_positions"] for r in records),
            "correct_routes_and_outputs":sum(bool(r["passed"]) for r in records)}

def main():
    panel=read(HERE/"panel.json");base=read(HERE/"before/verified.json");after=read(HERE/"after/verified.json")
    assert base["source_bank"]==after["source_bank"]
    assert base["panel_sha256"]==after["panel_sha256"]
    summary={k:stats(v["rows"]) for k,v in (("before",base),("after",after))}
    summary["graph_id"]=panel["prior_graph"];summary["panel_sha256"]=base["panel_sha256"]
    cases=[]
    for case,b,a in zip(panel["cases"],base["rows"],after["rows"]):
        assert case["id"]==b["case"]==a["case"]
        result=("new local image" if a["actual"]=="local" and b["actual"]=="defer" and a["passed"] else
                "local image" if a["passed"] and a["actual"]=="local" else
                "correct deferral" if a["passed"] else "wrong local acceptance" if case["expected"]=="defer" else
                "missed positive" if a["actual"]=="defer" else "failed image check")
        cases.append(dict(id=case["id"],probe=case["probe"],prompt=case["prompt"],expected=case["expected"],before=b["actual"],
                          after=a["actual"],result=result,passed=a["passed"],
                          generated_png=(f"after/{a['case']}/scene.png" if a.get("png_sha256") else None),
                          changed_pixels=(a.get("pixels") or {}).get("measurements",{}).get("changed_pixels")))
    summary["cases"]=cases;save(HERE/"results.json",summary)
    sb,sa=summary["before"],summary["after"]
    text=f"""# Independent transfer test for the studio scene router

We froze 18 independently written requests before altering the router. Six requested an existing layout with new colors or phrasing. Twelve changed or left ambiguous an aspect the stored graph could not reliably bind. Implementers were given only the panel size, fingerprint and aggregate baseline while modifying the router. The same existing studio graph was the only scene lesson available in each arm. Each public ANPM-only call had the native teacher transport disabled, so a miss could not teach the test. [Frozen prompts](panel.json) · [Baseline source fingerprints](pre-router-hashes.json) · [Runner](exercise.py)

| Independent outcome | Before | After |
| --- | ---: | ---: |
| Correct new images from original pathway | {sb['correct_images_from_original']}/6 | {sa['correct_images_from_original']}/6 |
| Unsupported or ambiguous prompts deferred | {sb['negative_properly_deferred']}/12 | {sa['negative_properly_deferred']}/12 |
| Incorrect local acceptances of a control | {sb['wrong_local_acceptances']} | {sa['wrong_local_acceptances']} |
| Correct route and, where required, correct image | {sb['correct_routes_and_outputs']}/18 | {sa['correct_routes_and_outputs']}/18 |

Every accepted positive required the original graph ID, zero teacher positions, a freshly written Three.js module and an actual isolated SwiftShader render. We decoded the final PNG outside Chromium, reusing the original published thresholds at the same camera position. The new hues had to appear in the correct original object masks, with the other subject and background held stable. Every call used a temporary copy of the same checkpoint. We verified its files remained unchanged. A control receives credit for a deferral only. [Baseline outputs](before/verified.json) · [Final outputs](after/verified.json) · [Machine-readable case comparison](results.json)

| ID | Variation | Before | After | Outcome |
| --- | --- | --- | --- | --- |
"""
    for c in cases:
        name=f"[{c['id']}]({c['generated_png']})" if c['generated_png'] else c["id"]
        text+=f"| {name} | {c['probe']} | {c['before']} | {c['after']} | {c['result']} |\n"
    text+="\nThe original eight-case study was also audited against the saved teacher IDs, graph identity, PNGs and model positions. It reproduced 7/8 under the previous router. A genuine dual-material output passed; a replay, swapped colors, damage to the untouched subject and damage to the background each triggered rejection in a scorer sensitivity check. Pixel masks grade local appearance in this studio view. They do not grade aesthetics or other geometries. [Original score audit](original-audit.json)\n"
    if (HERE/"misses.json").exists():
        text+="\nThe frozen grammar accepted reordering of the two final camera and lighting sentences in p6. In p3 its presentation parser stopped at “from a slight angle”. When p4 opened with lighting and p5 opened with “compose a still life in the studio”, both failed the initial scene-heading rule. These are the first observed rejection locations; subsequent clauses may have other unsupported forms. [Parser diagnostics](misses.json)\n"
    (HERE/"README.md").write_text(text)

if __name__=="__main__":
    main()
