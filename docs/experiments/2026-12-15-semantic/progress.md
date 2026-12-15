# Semantic routing implementation log

The checkout matches bd2b70b9c51d7d480cfa717cdb937aeba58a477d. Existing documentation changes and the previous audit are recorded in [the baseline](baseline/checkout.txt). The growing store was copied to ~/.cache/anpm/semantic/study/base for experiments. Port 18769 is the local native Inkling observer. Use the observer log in ~/.cache/anpm/semantic/study/inkling.jsonl for this run. No external teacher is enabled.

## Baseline and release criteria

A native counting callback at 260 received zero calls. In the same network-isolated process, the receipt clarification was recorded then discarded, the count question failed to persist, and the implicit price basis was silently bound as a unit price. The original conversation timer also started after dispatch. [Before](baseline/dialogue.jsonl)

The first end-to-end evaluation uses a separately authored panel of eight answerable or partial cases and four protected cases. The handover examples are development checks. Additional model and domain test sets are separate. Before fitting, set a CPU model budget of 16 MiB, warm application p95 under 40 ms on the installed-size store (previous release race median 21–25 ms), and no extra forward passes in off mode. Block default promotion for any new wrong accept, damaged retention, or no gain in freely written language. Keep legacy defaults available for comparison. [Panel hash](evaluation/frozen.sha256)

## Initial design checkpoint

The C++ architecture splits evidence, admitted operations and execution plans. The observer, worker, portable service and deployment artifact have distinct lifetimes. Save executable artifacts and disposable stores under the WSL cache. Log the evaluated bundle and remaining gates after disconnected replay.

## Checkpoint • 15 December 2026 JST

Work is in the WSL working tree, based on the SHA above. The [study report](README.md) has the scores and caveats. The local base weights are installed in `~/.cache/anpm/semantic-v1/active.lsm`. The new route defaults to off. The personal checkpoint directory was never the target of training, fixture qualification or promotion. The study observer was stopped after measurement.

| Work area | Implementation | How to resume |
|---|---|---|
| Request path | `src/request_engine.cpp`, `src/conversation.cpp`, `src/serve_main.cpp`, `scripts/moc_desktop.py` | The desktop and CLI call the same ABI. Check [before](baseline/dialogue.jsonl), [off](evaluation/dialogue-off.jsonl), [shadow](evaluation/dialogue-shadow.jsonl) and [assist](evaluation/dialogue.jsonl). The plugin gap, lost pending state and conversation timer were addressed. |
| Evidence and plans | `src/semantic{.cpp,.hpp,_contracts.hpp,_plan.cpp}`, `src/purchase_semantics.cpp`, `src/store.cpp` | Rebuild the disposable projection and replay controls. Model labels and verified reader joins are independent evidence. No planning or teaching changes are required to use the existing two-item records. |
| CPU model | `include/anpm/lsm.hpp`, `src/lsm*`, `cmake/` | [Training, split hashes and version operations](lsm/README.md). Do not tune on either opened panel. |
| Teaching | `src/semantic_teaching*`, `src/router_cycle.cpp`, `src/evidence_audit.cpp`, `src/maintenance.cpp` | [Replay the observation](teaching/README.md) in a copy. The worker publishes validated evidence. Use a separate model directory for experiments. |
| API and scenes | `src/portable_host.cpp`, `src/portable_server*.cpp`, `src/desktop_scene.cpp`, `src/oven_scene.cpp` | [Native host and negative controls](api/README.md) and [scene status](verification/scene-checks.md). |
| Existing knowledge | `src/percentage_keys.hpp`, `src/domains_core_internal.hpp`, `src/curriculum_worker.cpp`, serving and router worker | Foreground admission, worker and original teacher used different graph schema IDs. The graph key is now canonical on new writes with read compatibility for both historic C++ variants. No mass migration. |

## Rebuild and run locally

Use Ubuntu-20.04 WSL. Keep the versioned artifacts and caches off the Windows filesystem. `bash scripts/dev.sh info` reports the checkout-specific path. These commands write only to a fresh study directory, apart from build outputs.

~~~bash
set -euo pipefail
cd /home/david/projects/anpm
export CMAKE_BUILD_PARALLEL_LEVEL=2
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
export ANPM_BUILD_DIR="$HOME/.cache/anpm/20a8e6a8079f/build-Release"
export ANPM_STUDY_DIR="$(mktemp -d)"
B="$ANPM_BUILD_DIR"
W="$ANPM_STUDY_DIR"
D="$PWD/docs/experiments/2026-12-15-semantic"
E="$D/evaluation"
sha256sum -c "$E/frozen.sha256" "$E/transfer.sha256" "$D/lsm/freeze.sha256"
"$B/anpm-lsm" fit "$D/lsm/train.txt" "$W/base.lsm" encoder
sha256sum "$W/base.lsm"
# Frozen 169-record input on this workstation. No credentials or personal
# pathways are shipped. A different seed is a different experiment.
cp -a "$HOME/.cache/anpm/semantic/study/base" "$W/base"
cp -a "$W/base" "$W/candidate"
mkdir "$W/empty"
for item in fixture checks evaluation dialogue memory report teacher; do
  bash "$D/verification/compile.sh" "$item"
done
unshare -Urn "$W/fixture.bin" --qualify-isolated-copy "$W/candidate" > "$W/projection.json"
unshare -Urn "$W/memory.bin" "$W/base" "$W/candidate" > "$W/memory.json"
unshare -Urn "$W/checks.bin" "$W/base" "$W/candidate" "$W/base.lsm" "$W/empty" > "$W/controls.jsonl"
unshare -Urn "$W/dialogue.bin" "$W/candidate" assist > "$W/dialogue.jsonl"
unshare -Urn "$W/evaluation.bin" "$E/sealed.json" "$W/candidate" "$W/base.lsm" counterfactual 0
unshare -Urn "$W/evaluation.bin" "$E/sealed.json" "$W/candidate" "$W/base.lsm" manual 1 > "$W/manual.json"
for mode in off assist shadow assist-no-reader; do
  unshare -Urn "$W/evaluation.bin" "$E/sealed.json" "$W/candidate" "$W/base.lsm" "$mode" 11 > "$W/timed-$mode.json"
  unshare -Urn "$W/evaluation.bin" "$E/transfer.json" "$W/candidate" "$W/base.lsm" "$mode" 1 > "$W/transfer-$mode.json"
done
for mode in off assist; do
  for i in {0..11}; do
    unshare -Urn "$W/evaluation.bin" "$E/sealed.json" "$W/candidate" "$W/base.lsm" "$mode" 1 "$i"
  done > "$W/cold-$mode.jsonl"
done
cp "$E"/teacher*.jsonl "$W/"
(cd "$W" && ./report.bin > summary.json)
"$B/anpm-train" --store "$W/candidate" --evidence-audit
"$B/anpm-serve" --store "$W/candidate" --offline --check-live --json --semantic-mode assist \
  --semantic-model "$W/base.lsm" --prompt 'I paid $46 for three pins and two shirts. The pins cost $2. How much was each shirt?'
~~~

The last request produces the question. For a multi-turn example use [dialogue.cpp](verification/dialogue.cpp) or a single desktop session. Separate CLI invocations do not retain the signed pending state. To repeat the online measurement, use the documented local observer at 127.0.0.1 port 18769 and run `"$W/teacher.bin" "$E/sealed.json"` outside network isolation. The optional last argument is the zero-based restart row. Store a new trace. Never append duplicate completed rows. The [summary](evaluation/summary.json) uses the archived control and excludes duplicate/interrupted attempts from its denominator.

### Opt-in and rollback

In a newly launched desktop, use **Inference → Trace → assist**. Choose **shadow** for comparison, or **off** to restore legacy decisions without loading the model. CLI flags override `ANPM_SEMANTIC_MODE` and `ANPM_SEMANTIC_MODEL`. Use `-DANPM_ENABLE_LSM=OFF` in a separate CMake build to exclude the encoder. With no backend a verified reader may still answer. Other requests show a backend failure in the semantic trace and can use the original route. No pathway or teacher reset is required. For model publication, use the current model ID to guard `anpm-lsm publish` and `anpm-lsm rollback` as in the [tested example](lsm/README.md).

### Open gates

1. Collect new evidence for missing item roles and invalid joins, and distinguish unrecognized language from a missing capability on the three runner controls. The current planner has a bounded backward slice and typed links. It lacks general hierarchy search and arbitrary cross-domain residual work decomposition.
2. Extend the evidence exporter beyond qualified two-participant race observations. The existing worker runs automatically when enabled. Refitting and publishing the language model still require an explicit native update. Validate each new exporter against changed conditions before automating promotion.
3. Complete the legacy Python and scene front-end migration described in the [ownership inventory](../../implementation-language.md). Protect existing APIs and proofs. Measure GPU peak and a real mixed teacher pass on a new blinded panel before considering the global default.

## Reproduction result

A fresh scratch run of the commands above, using the tested Release build and the recorded online control, reproduced the exact 3,069,022-byte model (SHA-256 ec22d050be186b3f8baf5c85b9e7b56ca21e7d24b5e1d410b4cd8aa0f6668e8e), the 28 controls and the 170-record audit. Grade and answer matched in all 84 comparisons across the four repeated first-panel arms and three second-panel arms including the reader ablation. See the [command transcript](verification/reproduction.log), [independent timing repeat](verification/reproduction-summary.json) and [pre/post store digests](verification/snapshot-hashes.txt). Repeat timings are a separate measurement. No new Inkling calls were made during this reproduction. All 25 Release and 25 sanitizer checks passed after the percentage graph fix. The final fresh-interpreter sweep passed 884 tests across 176 modules with the real model fixture enabled, with no skips. The separate scene checks passed 12/12.
