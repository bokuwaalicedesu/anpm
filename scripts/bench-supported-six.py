"""Run the six archived compound requests with a grounded multimodal Inkling harness."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "benchmarks/six-supported"
PAIRED = ROOT / "docs/experiments/2026-12-07-skill-pairs/paired.json"
PAGE = "https://www.janiesmill.com/products/organic-oat-flakes-rolled-oats"
IMAGES = {"fresh-05":"oven", "fresh-09":"museum", "fresh-13":"radio"}
# These are delivery formats and tool interfaces. Expected visual values live in the grader.
CONTRACTS = {
    "fresh-01":"Answer with the vendor, bag size, quoted price, quantity, subtotal before tax/shipping, and source.",
    "fresh-05":"Read the actual attachment. State the setting on both scales, and explain why there are two scales.",
    "fresh-06":"Give the Fahrenheit amount and show the equation including its unit.",
    "fresh-09":"Implement the pictured page as one self-contained HTML document with accessible buttons for the pictured controls, working offline. Explain the controls in a sentence before the fenced HTML. Do not include external assets or libraries.",
    "fresh-11":"Use the supplied local calendar reading. Give the answer followed by a complete standalone SVG ticket in a fenced svg block with the weekday in a visible text element. Include no external resources.",
    "fresh-13":"Read the two visible scales, state each one with units and the signed difference in the order indicated. Deliver a standalone JavaScript snippet with a function logDifference(a,b) that logs the numerical difference; also call the function with the observed values. Use no Node-specific APIs.",
}


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def quote(replay):
    if replay:
        return json.loads(replay.read_bytes())
    source = PAGE+".js"
    body = subprocess.check_output(["curl", "--fail", "--silent", "--show-error", "--max-time", "20", source])
    data = json.loads(body)
    row = next(r for r in data["variants"] if r["title"] == "1 pound bag" and r["available"])
    price = Decimal(row["price"]) / Decimal(100)
    return {"tool":"retail unit quote", "merchant":"Janie's Mill", "product":data["title"],
            "currency":"USD", "price":str(price), "size":row["title"], "variant_id":row["id"],
            "page":PAGE, "feed":source, "fetched_utc":datetime.now(timezone.utc).isoformat(),
            "body_sha256":hashlib.sha256(body).hexdigest(),
            "scope":"US retail list price per bag; exclude tax, shipping and unquoted discounts."}


def tomorrow(instant, zone):
    day = datetime.fromisoformat(instant).astimezone(ZoneInfo(zone)).date() + timedelta(days=1)
    return {"tool":"local calendar", "reference_instant":instant, "zone":zone,
            "tomorrow":day.isoformat(),"weekday":day.strftime("%A")}


def prepare_images(output):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(chromium_sandbox=True)
        page = browser.new_page(device_scale_factor=1)
        for name in IMAGES.values():
            page.set_content((FIXTURES/(name+".svg")).read_text())
            page.locator("svg").screenshot(path=str(output/(name+".png")))
        browser.close()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--endpoint", default="http://127.0.0.1:18773")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--replay-quote", type=Path)
    args=ap.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=True)
    reportfile=out/"run.json"
    if reportfile.exists():
        raise SystemExit("Choose a new output directory")
    prepare_images(out)
    client=build_opener(ProxyHandler({}))
    with client.open(args.endpoint+"/props",timeout=5) as f: props=json.load(f)
    if not props["modalities"]["vision"]:
        raise RuntimeError("A multimodal Inkling endpoint is required")
    prior=json.loads(PAIRED.read_bytes())
    report={"started":datetime.now(timezone.utc).isoformat(),"status":"running","cases":[],
            "control_sha256":hashlib.sha256(PAIRED.read_bytes()).hexdigest(),"reference":prior["fixture_clock"],
            "native_model":prior["environment"]["model_sha256"],"model_path":props["model_path"],"upstream":props["build_info"],"ctx":props["default_generation_settings"]["n_ctx"],
            "server_n_predict":props["default_generation_settings"]["params"].get("n_predict"),
            "params":{"temperature":0,"seed":42,"max_tokens":-1,"cache_prompt":False},
            "quote_mode":"archived" if args.replay_quote else "live public retail feed",
            "source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    for case in prior["cases"]:
        k=case["id"]
        start=time.perf_counter()
        system="Complete the user's request directly. "+CONTRACTS[k]
        evidence=[]
        if k=="fresh-01":
            live_quote=quote(args.replay_quote)
            write(out/"quote.json", live_quote)
            evidence.append(live_quote)
        if k=="fresh-11":
            evidence.append(tomorrow(prior["fixture_clock"],"Asia/Seoul"))
        if evidence:
            system+="\nEvidence supplied by the harness:\n"+json.dumps(evidence,ensure_ascii=False)
        content=case["prompt"]
        if k in IMAGES:
            filename=IMAGES[k]+".png"
            image_data=(out/filename).read_bytes()
            evidence.append({"attachment":filename,"sha256":hashlib.sha256(image_data).hexdigest(),
                             "origin":"Original study fixture drawn for this follow-up"})
            content=[{"type":"image_url","image_url":{"url":"data:image/png;base64,"+base64.b64encode(image_data).decode()}},
                     {"type":"text","text":case["prompt"]}]
        payload={**report["params"],"model":props["model_alias"],
                 "messages":[{"role":"system","content":system},{"role":"user","content":content}],
                 "stream":False}
        row={"id":k,"name":case["name"],"prompt":case["prompt"],"system":system,"evidence":evidence}
        q=Request(args.endpoint+"/v1/chat/completions",json.dumps(payload).encode(),{"Content-Type":"application/json"})
        before_model=time.perf_counter()
        row["input_and_tool_ms"]=round((before_model-start)*1000,3)
        try:
            with client.open(q,timeout=2400) as f: result=json.load(f)
            row["model_call_ms"] = round((time.perf_counter()-before_model)*1000,3)
            choice=result["choices"][0]
            answer=choice["message"].get("content") or ""
            row.update(answer=answer,finish=choice["finish_reason"],usage=result.get("usage"),timings=result.get("timings"))
            artifacts = {"fresh-09": ("html", "museum.html"), "fresh-11": ("svg", "ticket.svg"),
                         "fresh-13": ("(?:javascript|js)", "radio.js")}
            if k in artifacts:
                lang, filename = artifacts[k]
                block = re.search(r"\x60{3}" + lang + r"\s*\n(.*?)\x60{3}", answer, re.S|re.I)
                if block:
                    (out/filename).write_text(block[1].strip()+"\n")
                    row["artifact"] = filename
        except HTTPError as exc:
            row.update(error=str(exc)+": "+exc.read().decode()[:1000])
        row["elapsed_ms"]=round((time.perf_counter()-start)*1000,3)
        report["cases"].append(row)
        write(reportfile,report)
        print(k, row.get("finish"),row.get("usage"),row.get("artifact"),row["elapsed_ms"],row.get("error"),flush=True)
    from moc_experiment_assets import collect_grounded_assets
    collect_grounded_assets(out, {"":report["cases"]})
    report["status"]="complete"
    write(reportfile,report)


if __name__=="__main__":
    main()
