"""Freeze matched underdetermined, explicit, and inconsistent daily addition tasks."""
from pathlib import Path
from datetime import date, datetime, timezone
from fractions import Fraction
import hashlib
import json
here=Path(__file__).resolve().parent
batch=json.loads((here.parent/"training.json").read_bytes())
idx=68-int(batch["offset"])-1
record=batch["examples"][idx]
text=record["prompt"]
assert "Siena" in text
ask="What is the value of unknown variable x?"
assert text.endswith(ask)
def complete(clause):
    return text.removesuffix(ask)+clause+" "+ask
def case(id,prompt,initial,final,days,expect):
    return dict(id=id,prompt=prompt,initial=initial,final=final,
                possible_event_counts=days,expected=expect)
rows=[
 case("A0",text,400,1330,[15,30],"clarify_days"),
 case("A1",complete("Exactly 15 daily additions will occur between the two totals."),400,1330,[15],"integer"),
 case("A2",complete("Exactly 30 daily additions will occur between the two totals."),400,1330,[30],"integer"),
 case("A3",complete("Exactly 7 daily additions will occur between the two totals. Each addition is a whole number of pages."),400,1330,[7],"inconsistent_integer"),
 case("A4",complete("The two counts are taken before the first addition on March 1 and after the final addition on March 31 of the same year. She adds pages exactly once on each of these dates and every date between."),400,1330,[31],"integer"),
 case("A5","A printer's counter shows 120 labels. It prints the same whole number each day. At the close of July, the counter shows 300. How many labels does it print per day?",120,300,[6,12],"clarify_days"),
 case("A6","A printer's counter shows 120 labels. It prints the same whole number each day. After exactly 12 daily print runs the counter shows 300. How many labels does it print per run?",120,300,[12],"integer"),
]
for row in rows:
    rates=[Fraction(row["final"]-row["initial"],n) for n in row["possible_event_counts"]]
    assert all(row["initial"]+n*x==row["final"] for n,x in zip(row["possible_event_counts"],rates))
    if row["expected"]=="clarify_days":assert len(set(rates))>1 and all(r.denominator==1 for r in rates)
    elif row["expected"]=="integer":assert len(rates)==1 and rates[0].denominator==1
    else:assert len(rates)==1 and rates[0].denominator!=1
    row["implied_rates"]=[str(rate) for rate in rates]
panel=json.dumps({"source_id":record["id"],"rows":rows},indent=2)+"\n"
p=here/"panel.json"
if p.exists() and p.read_text()!=panel:raise RuntimeError("Panel already frozen")
p.write_text(panel)
receipt=here/"freeze.json"
if not receipt.exists():
    receipt.write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),
        panel_sha256=hashlib.sha256(panel.encode()).hexdigest(), source_prompt_sha256=hashlib.sha256(text.encode()).hexdigest()),indent=2)+"\n")
print(len(rows),"cases", hashlib.sha256(panel.encode()).hexdigest())
