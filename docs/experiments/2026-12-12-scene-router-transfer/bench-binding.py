"""Time just the exact/parameterized/typed bind on one archived compiler result."""
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "research/scene-renderer"))
import scene_binding as binding
from scene_program import compile_scene, material_meshes


def lexical_only(prompt, desc):
    words = binding._tokens(prompt)
    if not words or not desc or desc.get("schema") != binding.SCHEMA:
        return None
    return binding._template_bind(words, desc)


def main():
    prior = HERE.parent / "2026-12-12-scene-pathways"
    cases = {r["id"]:r for r in json.loads((prior / "panel.json").read_text())["cases"]}
    d = binding.learn(cases["cold"]["prompt"], material_meshes(compile_scene((prior/"runs/cold/scene.mjs").read_text())))
    result = {"scope": "Single-process CPU-only binding, no renderer, storage, teacher or GUI. "
                       "Baseline reconstructs the pre-change lexical route from the same token, schema and slot-matching code. "
                       "Report medians of interleaved 150-call batch means in µs. No independent latency-tail claim.",
              "repetitions": 31, "calls_per_batch": 150, "cases": {}}
    for case_id in ("repeat","ring-green","reworded","layout"):
        prompt = cases[case_id]["prompt"]
        old, new = lexical_only(prompt, d), binding.bind_with_evidence(prompt, d)
        jobs = [("lexical_only",lexical_only),("public_with_evidence",binding.bind_with_evidence)]
        batches = {name:[] for name,_ in jobs}
        for rep in range(31):
            for name, fn in (jobs if rep % 2 == 0 else jobs[::-1]):
                start = perf_counter_ns()
                for _ in range(150):
                    fn(prompt,d)
                batches[name].append((perf_counter_ns()-start)/150_000)
        result["cases"][case_id] = {"old_accepted":old is not None,"new_accepted":new is not None,
            "new_method":new[1]["kind"] if new else None,"median_batch_us":{k:median(v) for k,v in batches.items()},
            "batch_means_us":batches}
        print(case_id,result["cases"][case_id]["median_batch_us"])
    (HERE/"binding-cost.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    main()
