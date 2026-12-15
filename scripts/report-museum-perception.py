"""Publish the frozen museum reader comparison from recorded outcomes and generated files."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL, SPATIAL, GOLD = "Original OCR","Spatial arrow check","Gold transcription"
ARMS = (ORIGINAL,SPATIAL,GOLD)
NAMES = {ORIGINAL:"ANPM · Original OCR",SPATIAL:"ANPM · Spatial arrow check",GOLD:"ANPM · Gold transcription"}
SLUGS = {arm:arm.lower().replace(" ","-") for arm in ARMS}
SUCCESS = {"correct page","correct abstention"}


def save(file, data):
    file.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")


def observations(method):
    checks=method["clicked_page_checks"]
    if not checks:
        return "No page emitted. "+method["reason"]
    return ". ".join(f"{key} {'passed' if ok else 'failed'}" for key,ok in checks.items()) + "."


def publish(folder):
    data=json.loads((folder/"results.json").read_bytes())
    old=data["earlier_diagnostic"]
    fresh=data["fresh_cases"]
    assets=folder/"assets"
    (assets/"inputs").mkdir(parents=True,exist_ok=True)
    def desc(arm):
        return {"directory":SLUGS[arm],"label":NAMES[arm]}
    save(assets/"views.json",[{"label":"Compare image readers","arms":[desc(ORIGINAL),desc(SPATIAL)]},
                              {"label":"Gold transcription control","arms":[desc(GOLD)]}])
    counts={arm:Counter(r["arms"][arm]["outcome"] for r in fresh) for arm in ARMS}
    med={arm:median(r["arms"][arm]["wall_ms"] for r in fresh) for arm in ARMS}
    title="Can ANPM distinguish an arrow from a dash in a museum sketch?"
    purpose="Hold the exhibit pathway fixed and test which reader can safely bind each tab to its panel."
    timing="One CPU observation per arm and sketch from graph lookup through perception and execution. Browser checks and output-file writes happen afterwards."
    methods=[
        ("Question",purpose),
        ("Baseline","ANPM executes the previously learned exhibit pathway with the original Tesseract reader and instruction parser."),
        ("Candidate","ANPM crops the gap after each tab label, checks pixel geometry for a right-pointing arrow, then uses the same stored pathway."),
        ("Diagnostic control","Gold supplies exact evaluator lines to the original parser. It bypasses OCR; the same parser and graph can still accept an invalid delimiter."),
        ("Frozen cases","Four new pairs share artwork within each pair. One sketch contains valid arrows, its partner replaces one arrow with a tilde, left arrow, blank or plain dash. One known earlier miss is shown separately."),
        ("Checking the page","A valid sketch must produce the expected title and each tab must reveal its assigned panel when clicked. A sketch missing a valid binding must abstain even if the emitted HTML works."),
        ("Timing",timing),("Limits","Small synthetic English panel, one observation per arm and case; general vision accuracy and production fallback latency remain open.") ]
    cases,pairs=[],[]
    for row in [old,*fresh]:
        uid=row["id"]
        base=folder/uid
        input_png=base/"input.png" if row is not old else ROOT/"docs/experiments/2026-12-07-grounded-pairs/heldout/museum.png"
        if sha256(input_png.read_bytes()).hexdigest()!=row["input_sha256"]:
            raise ValueError("Input no longer matches recorded PNG")
        copyfile(input_png, assets/"inputs"/(uid+".png"))
        spec=row["expected"]
        want="Serve both exhibit tabs" if spec["serve"] else "Abstain on the invalid tab binding"
        section="Earlier known failure" if row is old else "Fresh valid sketches" if spec["serve"] else "Fresh ambiguous or invalid marks"
        label=spec["title"]+" / "+uid
        arms=row["arms"]
        new=arms[SPATIAL]
        details={"case_id":uid,"prompt":want+". Input marks: "+" and ".join(x or "(blank)" for x in spec["marks"]),
                 "input_png":"assets/inputs/"+uid+".png","first_answer":observations(arms[ORIGINAL]),
                 "second_answer":observations(new),"gold_control_outcome":arms[GOLD]["outcome"],
                 "gold_control_ms":arms[GOLD]["wall_ms"],"gold_page_check":observations(arms[GOLD]),
                 "baseline_outcome":arms[ORIGINAL]["outcome"],"spatial_outcome":new["outcome"],"inspected_glyphs":new["glyphs"]}
        cases.append({"name":label,"group":section,"expected":want,"predicted":new["outcome"],"correct":new["outcome"] in SUCCESS,"details":details})
        def side(arm):
            record=arms[arm]
            return {"elapsed_ms":record["wall_ms"],"positions":record["inkling_positions"],
                    "route":NAMES[arm]+(" · page" if record["accepted"] else " · abstained"),
                    "grade":record["outcome"].capitalize(),"timing_scope":timing,"reason":record["reason"]}
        pairs.append({"id":uid,"name":label,"prompt":details["prompt"],"baseline":side(ORIGINAL),"candidate":side(SPATIAL)})
        for arm in ARMS:
            dest=assets/"cases"/uid/SLUGS[arm]
            dest.mkdir(parents=True,exist_ok=True)
            source=base/SLUGS[arm]
            for filename in ("render.png","exhibit.html"):
                if arms[arm]["accepted"]:
                    copyfile(source/filename,dest/filename)
            (dest/"decision.txt").write_text(f"{NAMES[arm]}\n{arms[arm]['outcome']}\n{observations(arms[arm])}\n{arms[arm]['wall_ms']:.3f} ms\n")
    metrics=[]
    for arm in ARMS:
        counts_arm=counts[arm]
        metrics += [{"label":NAMES[arm]+" · correct decisions","value":f"{sum(counts_arm[k] for k in SUCCESS)}/{len(fresh)}","scope":"Eight new sketches, four invalid"},
                    {"label":NAMES[arm]+" · false accepts","value":str(counts_arm["false acceptance"]),"scope":"Four sketches with an invalid binding"},
                    {"label":NAMES[arm]+" · median latency","value":f"{med[arm]:.3f} ms","scope":timing}]
    save(folder/"desktop-study.json",{"schema":"anpm.desktop-study.v1","iteration":"grounded-pathways","title":title,"description":purpose,
         "arm_names":[NAMES[ORIGINAL],NAMES[SPATIAL]],"overview":{"purpose":purpose,"architecture":"The same frozen tab-to-panel graph and compiled HTML procedure receive inputs from three readers.",
              "baseline":methods[1][1],"candidate":methods[2][1],"method":methods[4][1],"result":"Original reader 7/8, spatial reader 8/8, gold transcription 7/8. The earlier missed sketch also passed with the spatial reader.",
              "limits":methods[-1][1]},"cases":cases,"pairs":pairs,"method":[{"label":k,"value":v} for k,v in methods],"metrics":metrics,
         "sources":["README.md","results.json","assets/views.json"]})

    lines=["# Museum sketch perception","",purpose,"",
        "Eight fresh sketches tested whether the reader would serve all four valid pages and abstain on all four invalid bindings. The spatial reader did both. The original reader handled all valid pages but also accepted a plain dash. The gold-text control accepted that same dash. The parser can therefore accept a bad instruction even when its transcription is exact.",
        "","| Reader | Valid pages | Correct abstentions | False accepts | Median wall time |","| --- | ---: | ---: | ---: | ---: |"]
    for arm in ARMS:
        c=counts[arm]
        lines.append(f"| {NAMES[arm]} | {c['correct page']}/4 | {c['correct abstention']}/4 | {c['false acceptance']} | {med[arm]:.3f} ms |")
    lines += ["","## Earlier Coastal Archive sketch","",
        "The original reader declined the earlier sketch. The spatial reader inspected both small gaps after the tab labels. OCR had transcribed their arrows as a tilde and a dash. The corresponding crops contained 50 and 59 dark pixels and both passed the right-arrow geometry check. Both tabs then opened the correct panels. Gold transcription also passed. This known case is separate from the eight fresh decisions.",
        "","## Case-by-case results","","| Sketch | Original OCR | Spatial reader | Gold lines |","| --- | --- | --- | --- |"]
    for row in [old,*fresh]:
        line=[f"[{row['id']}](assets/inputs/{row['id']}.png)"]
        for arm in ARMS:
            a=row["arms"][arm]
            line.append(f"{a['outcome']} · {a['wall_ms']:.3f} ms")
        lines.append("| "+" | ".join(line)+" |")
    lines+=["","## Method",""]+[f"**{k}.** {v}\n" for k,v in methods]+[
        "The archived graph checkpoints kept their recorded digests. Every measured arm used zero Inkling positions. An abstention ends this isolated trial. Its latency does not include a production model fallback.",
        "","## Compare the assets","","Open **Experiments → 5 · Grounded computational pathways**, select this study, then **Assets**. Choose **Compare image readers** for the two ANPM readers. Choose **Gold transcription control** for the text-only reference. Every case includes a derived decision summary. Accepted cases also include their actual HTML and a browser screenshot. A pane without HTML indicates that reader emitted no page. The [input PNGs](assets/inputs) remain distinct from the [outputs by reader](assets/cases).",
        "","## Reproduce","","Run in the WSL checkout. The benchmark requires the browser-test Python environment, Chromium, Tesseract and WSLg for Tk’s image access. Use a new or empty output directory.","",
        "```bash",'out="$(mktemp -d /tmp/anpm-museum-perception.XXXXXXXX)"','"$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-museum-perception.py --output "$out"','bash scripts/dev.sh run python scripts/report-museum-perception.py "$out"',"```","",
        "[Frozen sketch specifications](../../../benchmarks/grounded/museum-glyphs-v1.json) · [Outcomes, per-tab checks, timings and hashes](results.json)"]
    (folder/"README.md").write_text("\n".join(lines)+"\n")


if __name__=="__main__":
    from argparse import ArgumentParser
    p=ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    publish(p.parse_args().folder.resolve())
