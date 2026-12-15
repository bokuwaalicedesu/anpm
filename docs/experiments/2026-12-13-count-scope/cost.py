"""Archive de-duplicated native teaching messages and report the actual measured costs."""
import gzip,json,sys
from hashlib import sha256
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_router_cycle import _save
from statistics import median
base=Path.home()/".local/state/anpm/pathways/router-teaching-v1/role-probes"
packs={}
def add(group,data,request):
    key=data["id"];row={k:data.get(k) for k in ("id","teacher_adapter","teacher_identity","finish_reason","answer","structured","prompt_rows","decode_rows","elapsed_ms","usage")}
    row.update(group=group,request=request)
    if key not in packs: packs[key]=row
for area in ("training","augmentation"):
    for filename in sorted((HERE/area).glob("*.json")):
        row=json.loads(filename.read_bytes());row=row.get("raw",row)
        key=sha256(row["source"].encode()).hexdigest()
        for p in sorted((base/key).glob("*.json")):
            data=json.loads(p.read_bytes());add(area,data,data["request"])
for p in sorted((HERE/"guard-language").rglob("*.json")):
    packet=json.loads(p.read_bytes())
    if isinstance(packet,dict) and isinstance(packet.get("native"),dict):
        add("guard_language",packet["native"],{k:v for k,v in packet.items() if k!="native"})
special={ident for entry in json.loads((HERE/"cardinal.json").read_bytes()) for ident in entry["teacher_ids"]}
for p in base.glob("*/*.json"):
    if not special:break
    data=json.loads(p.read_bytes());ident=data.get("id")
    if ident in special:
        add("cardinal",data,data["request"]);special.remove(ident)
ledger=HERE/"native-teaching-receipts.jsonl.gz"
with ledger.open("wb") as stream, gzip.GzipFile(filename="",fileobj=stream,mode="wb",mtime=0) as out:
    for k,row in sorted(packs.items()):
        out.write((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode())
def table(rows):
    return {"calls":len(rows),"prompt_positions":sum(r["prompt_rows"] for r in rows),
            "decode_positions":sum(r["decode_rows"] for r in rows),
            "sum_native_elapsed_s":round(sum(r["elapsed_ms"] for r in rows)/1000,3)}
blocks={label:table([row for row in packs.values() if row["group"]==label]) for label in sorted({row["group"] for row in packs.values()})}
ram=[json.loads(f.read_bytes()) for f in HERE.glob("*ram.json") if f.name not in {"clarification-ram.json"}]
floors={key:min(r["minimum_percent"][key] for r in ram if key in r["minimum_percent"]) for key in ("linux","windows_host")}
read=json.loads((HERE/"serving-readback.json").read_bytes())
numbers=[r["median_ms"] for r in read["development"][:12]]
summary={"total":table(list(packs.values())),"by_purpose":blocks,"archived_sha256":sha256(ledger.read_bytes()).hexdigest(),
  "archive_bytes":ledger.stat().st_size,"reserved_percent":10,"minimum_available_percent":floors,
  "earliest_watched_stage":min(r["started"] for r in ram),"latest_watched_stage":max(r["finished"] for r in ram),
  "serving_median_of_per_prompt_medians_ms":median(numbers),"serving_case_median_range_ms":[min(numbers),max(numbers)]}
_save(HERE/"training-cost.json",summary)
print(summary)
