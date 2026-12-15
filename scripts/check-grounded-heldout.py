"""Single, preregistered transfer run on learned graphs recovered from a completed paired study."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import runpy
from time import perf_counter

from playwright.sync_api import sync_playwright
from moc_grounded import bind, try_serve, QUANTITIES
from moc_ram import RamAdmissions

HERE = Path(__file__).resolve().parent
TEST = runpy.run_path(HERE/"check-grounded-transfer.py")
REFERENCE = TEST["REFERENCE"]
FROZEN = HERE.parent/"benchmarks/grounded/heldout-transfer-v1.json"
EXPECTED_SHA = "983a304f59874deb4656b2cd8cfb99892f1c69dae58d11883a14f724161a4569"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def independent_check(page,d,spec,answer,folder):
    if d=="retail":
        checks = {"unit_price":spec["unit_price"] in answer, "subtotal":spec["expected_subtotal"] in answer,
                  "quantity":f'{spec["bags"]} bags' in answer,"merchant":"Transfer quote" in answer,
                  "attribution":"https://example.org/frozen-quote" in answer}
    elif d=="temperature":
        checks = {"result":bool(re.search(re.escape(spec["expected_fahrenheit"])+r"\s*°?\s*F\b",answer)),
                  "equation":all(x in answer for x in (spec["input_celsius"],"9/5","32"))}
    elif d=="oven":
        checks = {"values":all(x in answer for x in spec["expected"]),"explains": "same temperature" in answer}
    elif d=="museum":
        html = TEST["artifact"](answer,"html")
        (folder/"exhibit.html").write_text(html)
        page.set_content(html)
        checks = {"new_title":page.get_by_role("heading",name=spec["replace"]["Museum Explorer"],exact=True).count()==1}
        panels = list(spec["expected_tab_panels"].items())
        for i in [1,0]:
            label, expected = panels[i]
            page.get_by_role("button",name=label,exact=True).click(timeout=2500)
            text=page.get_by_role("tabpanel").inner_text()
            checks[label]=all(x in text for x in expected) and all(x not in text for x in panels[1-i][1])
    elif d=="calendar":
        svg=TEST["artifact"](answer,"svg")
        (folder/"ticket.svg").write_text(svg)
        page.set_content(svg)
        labels=page.locator("svg text:visible").all_text_contents()
        checks={"weekday":spec["expected_weekday"] in labels,"city": any(spec["request_city"] in x for x in labels)}
    elif d=="radio":
        js=TEST["artifact"](answer,"js")
        (folder/"radio.js").write_text(js)
        outputs=[]
        worker=page.context.new_page()
        try:
            worker.on("console",lambda msg:outputs.append(msg.text))
            worker.add_script_tag(content=js)
            a,b=spec["expected_changed_logger"]["inputs"]
            worker.evaluate("([a,b])=>logDifference(a,b)",[a,b])
        finally:
            worker.close()
        expected=Decimal(spec["expected_mhz"])
        checks={"readings":all(val+" MHz" in answer for val in spec["replace"].values()),
                "signed_value":spec["expected_mhz"]+" MHz" in answer,"initial_console":len(outputs)==2 and
                abs(Decimal(outputs[0])-expected)<Decimal("0.000001"),"changed_console":len(outputs)==2 and
                Decimal(outputs[1])==spec["expected_changed_logger"]["difference"]}
    return checks


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study",type=Path)
    args=parser.parse_args()
    if digest(FROZEN)!=EXPECTED_SHA:
        raise ValueError("Held-out manifest changed")
    trial=json.loads((args.study/"run.json").read_bytes())
    if trial["status"]!="complete" or len(trial["phases"]["second"])!=6:
        raise ValueError("Wait for the completed real paired trial")
    store=RamAdmissions(args.study/"pathways")
    folder=args.study/"heldout"
    folder.mkdir(exist_ok=False)
    plan=json.loads(FROZEN.read_bytes())
    (folder/"frozen.json").write_bytes(FROZEN.read_bytes())
    hashes=lambda:{p.name:digest(p) for p in store.path.glob("*.apm")}
    result={"status":"running","started":datetime.now(timezone.utc).isoformat(),"frozen_sha256":EXPECTED_SHA,
            "checkpoint_hashes":hashes(),"source_sha256":{name:digest(HERE/name) for name in
            ("moc_grounded.py","moc_grounded_ops.py","moc_grounded_vision.py","check-grounded-heldout.py","check-grounded-transfer.py")},
            "cases":[],"method":"Changed prompts/evidence from frozen manifest, fresh recovered records, one execution per prompt and fixed independent checks. Only PNG pixels are passed to the OCR executor."}
    save=lambda:(folder/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    save()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(chromium_sandbox=True)
        ctx=browser.new_context(offline=True,accept_downloads=False,service_workers="block")
        page=ctx.new_page()
        for ref in trial["phases"]["second"]:
            p=ref["prompt"]
            d=bind(p)["domain"]
            spec=plan[d]
            inp={}
            if "replace" in spec:
                path=folder/(d+".png")
                image_digest=TEST["paint"](page,d,spec["replace"],path)
                inp["image"]=path
                evidence={"filename":path.name,"sha256":image_digest}
            elif d=="retail":
                p=p.replace("eight bags",QUANTITIES[spec["bags"]-1]+" bags")
                q={"merchant":"Transfer quote","currency":"USD","size":"1 pound bag","product":"Rolled oats",
                   "price":spec["unit_price"],"fetched_utc":"2026-12-01T00:00:00+00:00","page":"https://example.org/frozen-quote"}
                inp["quote"]=q
                evidence={"synthetic_quote":q}
            elif d=="calendar":
                p=p.replace("Seoul",spec["request_city"])
                inp["instant"]=spec["reference_utc"]
                evidence=dict(inp)
            else:
                p=p.replace("175",spec["input_celsius"])
                evidence={"input_celsius":spec["input_celsius"]}
            b=bind(p)
            start=perf_counter()
            res,reason=try_serve(store,b,**inp)
            elapsed=(perf_counter()-start)*1000
            row={"domain":d,"prompt":p,"evidence":evidence,"elapsed_ms":elapsed,"reason":reason,"trace":res["nodes"] if res else [],
                 "answer":res["answer"] if res else None,"status":"abstained" if not res else "ungraded",
                 "inkling_positions":0}
            if res:
                try:
                    row["checks"]=independent_check(page,d,spec,res["answer"],folder)
                    row["status"]="passed" if all(row["checks"].values()) else "wrong"
                except Exception as exc:
                    row["status"]="grader_error"
                    row["error"]=str(exc)[:1500]
            result["cases"].append(row)
            save()
        ctx.close()
        browser.close()
    result["checkpoints_unchanged"]=result["checkpoint_hashes"]==hashes()
    result["status"]="complete"
    save()
    for row in result["cases"]:
        print(row["domain"],row["status"],row["reason"])


if __name__=="__main__":
    main()
