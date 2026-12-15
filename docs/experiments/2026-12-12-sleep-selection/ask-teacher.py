"""Ask the frozen local Inkling model for candidate sharing layouts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"scripts"))
from path_native_client import ask
from moc_ram_guard import guarded_training

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
prompt = (HERE/"teacher-prompt.txt").read_text()
with guarded_training() as guard:
    guard.check()
    start = perf_counter()
    run = ask(prompt, mode="control", namespace="anpm-sleep-layout", save=False, pieces=False,
              messages=[{"role":"system","content":"Give one short proposal. Use fewer than 70 output words."},
                        {"role":"user","content":prompt}],
              chat_kwargs={"reasoning_effort":"none","enable_thinking":False}, max_tokens=2048,
              on_event=lambda event: guard.check() if guard.error else None)
    result = {k:run[k] for k in ("id","answer","prompt_rows","decode_rows","engine_timings","finish_reason","rendered_prompt")}
    result.update(wall_ms=(perf_counter()-start)*1000, prompt_sha256=sha256(prompt.encode()).hexdigest(),
                  ram_after=guard.check())
args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
print(result["answer"], result["wall_ms"])
