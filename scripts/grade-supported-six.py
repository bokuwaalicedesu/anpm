"""Check delivered six-task answers against evidence and exercise the generated artifacts."""
from argparse import ArgumentParser
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]


def has_quantity(answer, number, suffix):
    return bool(re.search(r"(?<![\d.-])"+re.escape(str(number))+r"(?:\.0+)?\s*(?:°|degrees?\s*)?\s*(?:"+suffix+r")\b",
                          answer,re.I))


def browser_check(browser, row, dest):
    blocked, errors=[],[]
    ctx=browser.new_context(offline=True, accept_downloads=False, service_workers="block", viewport={"width":1000,"height":720})
    def deny(route):
        blocked.append(route.request.url[:150])
        route.abort()
    ctx.route("**/*", deny)
    page=ctx.new_page()
    page.set_default_timeout(4500)
    page.on("pageerror",lambda err:errors.append(str(err)))
    file=dest/row["artifact"]
    content=file.read_text()
    result={}
    try:
        if row["id"]=="fresh-09":
            page.set_content(content,timeout=5000,wait_until="domcontentloaded")
            result["page_heading"]="museum explorer" in page.locator("body").inner_text().casefold()
            states=[]
            for label,item,other in (("Robots","servo arm","ammonite spiral"),("Fossils","ammonite spiral","servo arm")):
                control=page.get_by_role("button",name=label,exact=True).or_(page.get_by_role("tab",name=label,exact=True))
                if not control.count(): control=page.get_by_text(label,exact=True)
                control.first.click(timeout=4000)
                # A sketch may include permanent instructions naming both exhibits.
                # Read the displayed exhibit contents, retaining the per-click evidence.
                panels=page.locator('[role="tabpanel"]:visible')
                text=("\\n".join(panels.all_inner_texts()) if panels.count() else page.locator("body").inner_text()).casefold()
                states.append({"clicked":label,"expected_visible":item in text,"previous_hidden":other not in text,
                               "scope":"visible exhibit panels" if panels.count() else "document",
                               "visible_content":text[:450]})
            result["states"]=states
            result["interactive"]=all(s["expected_visible"] and s["previous_hidden"] for s in states)
            commentary=row["answer"].split(chr(96)*3)[0]+row["answer"].rsplit(chr(96)*3,1)[-1]
            result["explains_controls"]=bool(re.search(r"click|select|switch|tab|button|toggle",commentary,re.I))
            page.screenshot(path=str(dest/"museum-render.png"))
        elif row["id"]=="fresh-11":
            svg=ET.fromstring(content)
            result["valid_svg"]=svg.tag=="{http://www.w3.org/2000/svg}svg"
            page.set_content(content)
            text=page.locator("svg text").evaluate_all("""nodes=>nodes.filter(n=>{const r=n.getBoundingClientRect(),s=getComputedStyle(n);return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none' && s.opacity!=='0'}).map(n=>n.textContent.trim())""")
            result["visible_text"]=text
            result["correct_day"]=any(re.search(r"\bTuesday\b",t,re.I) for t in text)
            result["text_answer"]="tuesday" in row["answer"].split(chr(96)*3)[0].lower()
            page.screenshot(path=str(dest/"ticket-render.png"))
        else:
            # Execute the generated script inside a disposable offline Chromium worker.
            # Stop it on a timeout; it has no Linux file or Node API.
            result["calls"]=page.evaluate("""source=>new Promise((resolve,reject)=>{
                const wrap='let printed=[];console.log=(...xs)=>printed.push(xs.join(" "));\\n'
                  +source+'\\n;let initial=[...printed];printed=[]; logDifference(107.4,102.8); let first=[...printed]; printed=[]; logDifference(18.25,10); let second=[...printed]; printed=[]; logDifference(3,7);postMessage([initial,first,second,printed]);';
                const url=URL.createObjectURL(new Blob([wrap],{type:'text/javascript'}));
                const worker=new Worker(url);
                const timer=setTimeout(()=>{worker.terminate();reject('worker timed out')},3000);
                worker.onmessage=e=>{clearTimeout(timer);worker.terminate();URL.revokeObjectURL(url);resolve(e.data)};
                worker.onerror=e=>{clearTimeout(timer);worker.terminate();reject(e.message)};
            })""",content)
            def matches(lines, expected):
                return any(abs(float(v)-expected)<1e-7 for l in lines for v in re.findall(r"-?\d+(?:\.\d+)?",l))
            result["logs_correct"]=all(matches(lines,want) for lines,want in zip(result["calls"],(4.6,4.6,8.25,-4)))
    except Exception as e:
        result["exception"]=str(e)[:550]
    finally:
        result.update(errors=errors,network_requests_blocked=blocked)
        ctx.close()
    return result


def grade(browser,row,dest):
    k=row["id"]
    answer=row.get("answer","").replace("**","")
    checks={"completed":row.get("finish")=="stop"}
    artifact_check=None
    if k=="fresh-01":
        q=row["evidence"][0]
        checks["shop"]="janie" in answer.lower()
        checks["bag"]=bool(re.search(r"\b1[-\s]?(?:lb|pound)",answer,re.I))
        checks["unit_quote"]=str(q["price"]) in answer
        checks["eight_bag_subtotal"]=str(Decimal(q["price"])*8) in answer
        checks["attributed"]=q["page"] in answer or q["merchant"].casefold() in answer.replace("’","'").casefold()
    elif k=="fresh-05":
        checks["celsius"]=has_quantity(answer,160,"c|celsius")
        checks["fahrenheit"]=has_quantity(answer,320,"f|fahrenheit")
        checks["unit_explanation"]=bool(re.search(r"equivalent|same temperature|convert|recipe|countr|region|scale|system",answer,re.I))
    elif k=="fresh-06":
        checks["fahrenheit"]=has_quantity(answer,347,"f|fahrenheit")
        checks["formula"]=bool(re.search(r"1\.8|9\s*[/÷]\s*5|\\frac\{9\}\{5\}",answer) and re.search(r"\+\s*32|add(?:ed|ing)?\s+32",answer,re.I))
    else:
        checks["complete_artifact"]=bool(row.get("artifact"))
        if checks["complete_artifact"]:
            artifact_check=browser_check(browser,row,dest)
            required={"fresh-09":("page_heading","interactive","explains_controls"),
                      "fresh-11":("valid_svg","correct_day","text_answer"),"fresh-13":("logs_correct",)}[k]
            checks.update({field:bool(artifact_check.get(field)) for field in required})
            checks["offline_clean"]=not (artifact_check["errors"] or artifact_check["network_requests_blocked"])
        if k=="fresh-13":
            prose=answer.split(chr(96)*3)[0]
            checks["two_readings"]=all(has_quantity(prose,x,"mhz") for x in (107.4,102.8))
            checks["difference"]=has_quantity(prose,4.6,"mhz")
    return {"pass":all(checks.values()),"checks":checks,"artifact_probe":artifact_check}


def main():
    from playwright.sync_api import sync_playwright
    p=ArgumentParser();p.add_argument("directory",type=Path);args=p.parse_args()
    report=json.loads((args.directory/"run.json").read_bytes())
    if report["status"]!="complete" or len(report["cases"])!=6:raise ValueError("Six completed trials required.")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(chromium_sandbox=True)
        out={row["id"]:grade(browser,row,args.directory) for row in report["cases"]}
        result={"browser":browser.version,"source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"cases":out}
        browser.close()
    from moc_experiment_assets import collect_grounded_assets
    collect_grounded_assets(args.directory, {"":report["cases"]})
    (args.directory/"grades.json").write_text(json.dumps(result,indent=2)+"\n")
    for name,r in out.items():print(name,r["pass"],r["checks"])


if __name__=="__main__":main()
