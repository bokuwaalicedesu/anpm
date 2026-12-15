"""Exercise admitted programs on six declared changed inputs and independent rejection gates.

PNG inputs are rendered during fixture preparation. The pathway runtime receives only the
PNG path and the original natural-language prompt; it never sees the drawing source.
"""
from argparse import ArgumentParser
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys
import time

from playwright.sync_api import sync_playwright
from moc_grounded import bind, try_serve
from moc_ram import RamAdmissions

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT/"benchmarks/six-supported"
REFERENCE = ROOT/"docs/experiments/2026-12-07-six-supported"
FENCE = chr(96)*3
CHANGES = {
    "oven": {"160":"205","320":"401"},
    "museum": {"Museum Explorer":"City Museum","Fossils":"Maps","Robots":"Tools","Fossil Hall":"Map Room",
               "Robot Lab":"Tool Room","Ammonite spiral":"River atlas","Servo arm":"Steel hammer"},
    "radio": {"107.4":"99.2","102.8":"108.5","Tuner A − Tuner B":"Tuner B − Tuner A"},
}
FAULTS = {"oven":{"320 °F":"480 °F"}, "radio":{"Tuner A − Tuner B":"Tuner A + Tuner B"},
          "museum":{"Robots tab":"Fossils tab"}}


def paint(page, domain, edits, dest):
    drawing = (TEMPLATES/(domain+".svg")).read_text()
    for before,after in edits.items():
        if before not in drawing:
            raise ValueError(f"Fixture has no {before}")
        drawing = drawing.replace(before,after)
    page.set_content(drawing)
    page.locator("svg").screenshot(path=str(dest))
    return hashlib.sha256(dest.read_bytes()).hexdigest()


def artifact(answer,language):
    m = re.search(FENCE+language+r"\n(.*?)"+FENCE,answer,re.S)
    if m is None:
        raise ValueError("Missing artifact")
    return m[1]


def outcome(page, domain, answer):
    if domain=="retail":
        return {"merchant":"Transfer mill" in answer,"quantity_and_subtotal":"3 bags" in answer and "17.10" in answer,
                "new_cost":"5.70" in answer,"source":"https://example.org/quote" in answer}
    if domain=="temperature":
        return {"new_fahrenheit":bool(re.search(r"9\.5\s*°F",answer)),"worked_input":"-12.5" in answer}
    if domain=="oven":
        return {"celsius":"205 °C" in answer,"fahrenheit":"401 °F" in answer,
                "explanation":"same temperature" in answer}
    if domain=="calendar":
        page.set_content(artifact(answer,"svg"))
        return {"correct_weekday":"Friday" in page.locator("svg text:visible").all_text_contents(),
                "correct_zone":"Los Angeles" in page.locator("svg").text_content()}
    if domain=="museum":
        page.set_content(artifact(answer,"html"))
        checks = {"new_title":page.get_by_role("heading",name="City Museum").count()==1}
        for label,title,body,other in (("Tools","Tool Room","Steel hammer","River atlas"),("Maps","Map Room","River atlas","Steel hammer")):
            page.get_by_role("button",name=label,exact=True).click(timeout=2500)
            text = page.get_by_role("tabpanel").inner_text()
            checks[label] = title in text and body in text and other not in text
        return checks
    # The candidate snippet is emitted only by the local bounded renderer. Exercise it
    # in a fresh offline browser document, capturing actual console events.
    code = artifact(answer,"js")
    ctx = page.context
    js = ctx.new_page()
    outputs = []
    js.on("console",lambda msg:outputs.append(msg.text))
    try:
        js.add_script_tag(content=code)
        js.evaluate("logDifference(-2, 8)")
        js.evaluate("logDifference(21, 2)")
    finally:
        js.close()
    values = [Decimal(x) for x in outputs]
    return {"inputs":"Tuner B: 108.5 MHz" in answer and "Tuner A: 99.2 MHz" in answer,
            "signed_order":"9.3 MHz" in answer,"executed_changed_inputs":len(values)==3 and
            all(abs(a-b)<Decimal("0.000001") for a,b in zip(values,map(Decimal,("9.3","-10","19"))))}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    out = args.output or args.directory/"transfer.json"
    fixtures = out.parent/"transfer-inputs"
    fixtures.mkdir(parents=True,exist_ok=True)
    store = RamAdmissions(args.directory/"pathways")
    refs = json.loads((REFERENCE/"run.json").read_text())["cases"]
    state = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in store.path.glob("*.apm")}
    result = {"recorded":datetime.now(timezone.utc).isoformat(), "schema":"anpm.grounded-transfer.v1",
              "method":"Reload binary admissions, change the actual request-time evidence, check newly computed answers and exercise produced artifacts with separate expectations. Each control must defer before delivering an answer.",
              "neural_backend":"No Inkling endpoint is called by this verifier. Tesseract LSTM reads each image.",
              "script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "checkpoint_sha256":state, "cases":[], "controls":[]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(chromium_sandbox=True)
        ctx = browser.new_context(offline=True,accept_downloads=False,service_workers="block")
        page = ctx.new_page()
        for sample in refs:
            prompt = sample["prompt"]
            domain = bind(prompt)["domain"]
            inputs = {}
            faulty = {}
            if domain in CHANGES:
                path = fixtures/(domain+".png")
                h = paint(page,domain,CHANGES[domain],path)
                inputs = {"image":path}
                bad = fixtures/(domain+"-invalid.png")
                paint(page,domain,FAULTS[domain],bad)
                faulty = {"image":bad}
                data = {"image":path.name,"sha256":h,"changes":CHANGES[domain]}
            elif domain=="retail":
                prompt = "Find the current price for oats and give the subtotal for three bags."
                quote = json.loads((REFERENCE/"quote.json").read_bytes())
                quote.update(merchant="Transfer mill",price="5.70",size="2 pound bag",page="https://example.org/quote",
                             product="Rolled oats",fetched_utc="2026-10-30T01:02:03+00:00")
                inputs = {"quote":quote}
                faulty = {"quote":dict(quote,product="Wheat")}
                data = {"count":3,"synthetic_quote":quote}
            elif domain=="temperature":
                prompt="Convert -12.5 Celsius to Fahrenheit and show the calculation."
                data={"source_celsius":-12.5}
            else:
                prompt="Give tomorrow’s weekday in Los Angeles and make an SVG ticket showing it."
                inputs={"instant":"2026-12-31T16:30:00+00:00"}
                faulty={"instant":"2026-12-31"}
                data=inputs
            b=bind(prompt)
            start=time.perf_counter()
            res,reason=try_serve(store,b,**inputs)
            elapsed=(time.perf_counter()-start)*1000
            checks=outcome(page,domain,res["answer"]) if res else {}
            result["cases"].append({"domain":domain,"prompt":prompt,"input":data,"elapsed_ms":elapsed,"reason":reason,
                                    "passed":bool(checks) and all(checks.values()),"checks":checks,
                                    "trace":res["nodes"] if res else [],"answer":res["answer"] if res else None})
            control_prompt=prompt+" Also email it." if domain=="temperature" else prompt
            ctrl,why=try_serve(store,bind(control_prompt),**faulty)
            result["controls"].append({"domain":domain,"prompt":control_prompt,
                "changed_evidence":FAULTS.get(domain,{"retail":"wrong product","calendar":"reference missing UTC offset",
                                                     "temperature":"additional unsupported instruction"}.get(domain)),
                "rejected":ctrl is None,"reason":why})
        ctx.close()
        browser.close()
    after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in store.path.glob("*.apm")}
    result["checkpoints_unchanged"]=(state==after)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print([(r["domain"],r["passed"]) for r in result["cases"]])
    print([(r["domain"],r["rejected"]) for r in result["controls"]])
    return int(not all(r["passed"] for r in result["cases"]) or not all(r["rejected"] for r in result["controls"]) or state!=after)


if __name__=="__main__":
    sys.exit(main())
