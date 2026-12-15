"""Apply deliberate faults to copies of delivered artifacts and check the grading probes."""
import argparse
import json
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    folder = parser.parse_args().folder
    grade = runpy.run_path(str(Path(__file__).with_name("grade-supported-six.py")))["grade"]
    run = json.loads((folder/"run.json").read_bytes())
    rows = {r["id"]:r for r in run["cases"]}
    result = {}
    with sync_playwright() as pw, TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(chromium_sandbox=True)
        dest = Path(tmp)
        for k, fault in (("fresh-09","disable tab event handlers"), ("fresh-11","change ticket weekday"),
                         ("fresh-13","log the original answer for every input")):
            row = rows[k]
            source = (folder / row["artifact"]).read_text()
            if k == "fresh-09":
                source = re.sub(r"<script\b.*?</script\s*>","",source,flags=re.S|re.I)
            elif k == "fresh-11":
                source = source.replace("Tuesday","Wednesday")
            else:
                source = 'function logDifference(a,b){console.log(4.6)}; logDifference(107.4,102.8);\n'
            (dest / row["artifact"]).write_text(source)
            observation = grade(browser,row,dest)
            result[k] = {"fault":fault, "rejected":not observation["pass"], "probe":observation}
        browser.close()
    (folder/"negative-controls.json").write_text(json.dumps(result,indent=2)+"\n")
    if not all(r["rejected"] for r in result.values()):
        raise RuntimeError("At least one faulty artifact passed its control")

if __name__ == "__main__":
    main()
