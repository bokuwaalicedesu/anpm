"""Two bounded visual checks for the article, using a local vision server and Chromium."""
import argparse
import base64
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener

from playwright.sync_api import sync_playwright

SKETCH_HASH = "31e321ff01f74aeaadae807fbbe57f915c7ed0c6db813f0b77d955fc30f3cea4"


def vision(endpoint, image, prompt, budget, schema, mode):
    begin = time.perf_counter()
    data_url = "data:image/png;base64," + base64.b64encode(image).decode()
    if mode == "prompt-json":
        fields = ", ".join(schema["properties"])
        prompt += f" Reply with one JSON object with these keys: {fields}."
    messages = [{"role": "user", "content": [{"type":"image_url","image_url":{"url":data_url}},
                                             {"type":"text","text":prompt}]}]
    payload = {"model":"anpm-inkling-2-mini","messages":messages,"temperature":0,"seed":42,
               "max_tokens":budget, "cache_prompt":False}
    if mode == "native-schema":
        payload.update(response_format={"type":"json_object","schema":schema}, reasoning_budget_tokens=0)
    req = Request(endpoint+"/v1/chat/completions",json.dumps(payload).encode(),{"Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(req,timeout=90) as response:
        result=json.load(response)
    choice=result["choices"][0]
    text=choice["message"].get("content") or ""
    try:
        parsed=json.loads(re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$","",text))
    except ValueError:
        parsed=None
    return {"mode":mode,"prompt":prompt,"max_tokens":budget,"response":text,"parsed":parsed,"stop":choice["finish_reason"],
            "usage":result["usage"],"wall_ms":round((time.perf_counter()-begin)*1000,2)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default="http://127.0.0.1:18773")
    parser.add_argument("--mode", choices=["native-schema","prompt-json"], default="native-schema")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sketch",type=Path, default=Path.home()/".cache/anpm/inkling-article/napkin-sketch.png")
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    sketch=args.sketch.read_bytes()
    if hashlib.sha256(sketch).hexdigest()!=SKETCH_HASH:
        raise ValueError("Expected the published Trip Split sketch")
    money_schema={"type":"object","properties":{field:{"type":"integer"} for field in ("new_total","ana_pays_cleo","ben_pays_cleo")},
                  "required":["new_total","ana_pays_cleo","ben_pays_cleo"],"additionalProperties":False}
    calc=vision(args.endpoint,sketch,"Save the draft expense exactly as shown. Read the original data, calculate the new trip total and settlement amounts in whole dollars. Return the three requested fields.",1536 if args.mode=="prompt-json" else 768,money_schema,args.mode)
    calc["expected"]={"new_total":495,"ana_pays_cleo":30,"ben_pays_cleo":135}
    calc["correct"]=calc["parsed"]==calc["expected"]
    (args.output/"sketch-math.json").write_text(json.dumps(calc,indent=2)+"\n")
    print("Sketch arithmetic",calc["parsed"],calc["correct"],flush=True)

    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={"width":800,"height":420},offline=True,accept_downloads=False)
        page=context.new_page()
        page.set_content("""<style>body{font:22px sans-serif;margin:50px;background:#efeee8;color:#172d27}
        button{font:20px sans-serif;margin-right:18px;padding:15px;background:white}
        </style><h1>Trip notebook</h1><p>Choose a view</p>
        <button>Notes</button><button>Expenses</button><button>Balances</button>
        <h2>Notes</h2><script>document.querySelectorAll('button').forEach(b=>b.onclick=()=>document.querySelector('h2').textContent=b.textContent)</script>""")
        shot=page.screenshot(path=str(args.output/"screen.png"))
        schema={"type":"object","properties":{"label":{"type":"string"}},"required":["label"],"additionalProperties":False}
        click=vision(args.endpoint,shot,"From the displayed page, choose the single button to see what each traveler owes. Return its visible label.",512 if args.mode=="prompt-json" else 256,schema,args.mode)
        choice=click["parsed"].get("label","") if isinstance(click["parsed"],dict) else ""
        control=page.get_by_role("button",name=choice,exact=True)
        if choice and control.count()==1:
            control.click()
        click["initial_view"]="Notes"
        click["observed_view"]=page.locator("h2").inner_text()
        click["passed"]=click["observed_view"]=="Balances"
        click["scope"]="One action on a fixed local page using an exact visible button label. No network, shell, external service or generated agent."
        (args.output/"one-action.json").write_text(json.dumps(click,indent=2)+"\n")
        print("Browser step",choice,click["observed_view"],click["passed"],flush=True)
        browser.close()


if __name__=="__main__":
    main()
