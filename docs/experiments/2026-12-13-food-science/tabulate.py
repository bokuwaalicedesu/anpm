"""Refresh the Markdown paired timing table from completed request receipts."""
from pathlib import Path
import json

root = Path(__file__).parent
read = lambda name: json.loads((root/name).read_bytes())
locals_ = {r["case"]:r for r in read("checked/fresh.json") if r["group"]=="positive"}
runs = [r for r in read("checked/bypass.json") if r["repetition"]==2]
assert len(runs)==len(locals_)==6 and all(r["finish_reason"]=="eos" for r in runs)
table = [
    "## Measured routes", "",
    "Each prompt was sent twice directly to the resident Inkling service. The first is excluded. Model-slot contention added queue time to the second calls, so the table also reports the engine's own prefill plus decode time. The retained receipts show how many prompt positions were actually cached. Every local answer used zero teacher positions. Inkling wrote its own free-form answer and often gave more detail than ANPM's short three-edge explanation. The timings include those output-length differences. [Direct controls](checked/bypass.json) · [ANPM calls](checked/fresh.json)", "",
    "| Food | Inkling only, second call wall | Inkling core inference | Teacher positions | ANPM only, wall |",
    "|---|---:|---:|---:|---:|"]
for r in runs:
    local=locals_[r["case"]]
    food=local["food_science"]["paths"][0][0]["start"].title()
    timings=r["engine_timings"]
    seconds=(timings["prompt_ms"]+timings["predicted_ms"])/1000
    table.append(f'| {food} | {r["wall_ms"]/1000:.2f} s | {seconds:.2f} s | {r["prompt_rows"]+r["decode_rows"]} | {local["elapsed_ms"]:.3f} ms |')
report=root/"README.md"
s=report.read_text()
start=s.find("## Measured routes")
end=s.index("## Reproduction")
report.write_text(s[:(end if start==-1 else start)]+"\n".join(table)+"\n\n"+s[end:])
