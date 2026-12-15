# Reading the desktop throughput meter

**Visible answer / wall** divides the number of Inkling tokenizer IDs in the final visible text by the full request time in seconds. The same measurement applies to Inkling, mixed and ANPM-only requests. The counter runs after the request on a separate thread. Leading and trailing whitespace are preserved. An unavailable tokenizer or a missing request duration leaves the rate unavailable.

**Inkling decode** shows a live estimate across at most 32 sampled-token events from the same foreground call. The viewer divides the change in token index by the change in the native monotonic timestamp. The final readout uses the engine’s reported decode rate. The first token is sampled from prompt logits. In pinned llama.cpp, 94 samples therefore correspond to 93 timed decode steps. For a mixed request with multiple teacher calls the viewer sums timed steps and divides by their total decode time. Background qualification probes have separate receipts.

**Prefill** reports the engine’s prompt processing rate. A completed ANPM-only request shows its visible-answer rate and “no model call” for the two Inkling measurements. An older saved trace with missing engine timings displays “timing unavailable.”

The sky-color run produced 27 visible tokens in 2.290 s, or 11.8 visible tok/s. The native engine reported 58.6 decode tok/s and 89.4 prefill tok/s. The archived local two-clause case gives a different comparison using the same visible-answer metric. [Live native window](inference-tokens-live.png) · [Restored native receipt](inference-tokens-final.png) · [ANPM-only two-clause result](inference-tokens-anpm-study.png) · [Measured routes](meter-results.json) · [Sky-color timings](meter-live.json)

## Offline token counts in WSL

From the Linux checkout, use the pinned b12622 CPU source and the same Inkling GGUF. The first command prepares the CPU build when installing on a fresh system. The second builds the standalone tokenizer target.

```bash
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cpu
engine_dir="${ANPM_ENGINE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/anpm}"
bash scripts/dev.sh run cmake --build "$engine_dir/build/llama.cpp-b12622-cpu" --target llama-tokenize --parallel 4
printf '%s' '401 °F' | "$engine_dir/build/llama.cpp-b12622-cpu/bin/llama-tokenize" \
  --model "$engine_dir/models/Inkling-2-Mini-8GB-32K.gguf" \
  --stdin --ids --no-bos --no-parse-special --no-escape --log-disable
```

This example returns three token IDs. The service first tries the local server with the expected model and can fall back to the standalone executable. Override the executable with `ANPM_INKLING_TOKENIZER` and the GGUF path with `ANPM_INKLING_MODEL` if the deployment uses different locations.
