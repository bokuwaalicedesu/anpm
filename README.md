# Adaptive Neural Pathway Memory

ANPM investigates when a validated numerical procedure can replace repeated model computation while retaining correct behavior on fresh inputs. This milestone establishes the local model, modifiable inference engine and measurement environment.

## Working in WSL

The working repository is `/home/david/projects/anpm` on Ubuntu 20.04.6 WSL2. The engine, weights and build trees live under `~/.local/share/anpm`. All commands below run in the Linux shell.

```bash
cd ~/projects/anpm
bash scripts/dev.sh info
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

New project code uses C++20 and GCC 13. The numerical experiment environment uses Python 3.12.16. The helper uses uv to install the packages in `uv.lock` into a per-checkout virtual environment on ext4. The host prerequisites are Bash, Git, uv, GCC/G++ 13 and access to the WSL NVIDIA driver. The source build helper provisions CUDA compiler components under the ANPM user directory. [Build and toolchain details](docs/engine-build.md)

## Local model

The checkpoint is **Inkling 2 Mini, 8GB-32K GGUF**. The current text-only research configuration uses a 2,048-token context, one request slot and full GPU layer offload. The 32K in the filename identifies the quantization variant. Increasing the served context requires a separate memory measurement.

To run a one-request smoke test from an idle GPU, use the following command. It starts its own server, checks the arithmetic result and placement, records the token and memory counters, and shuts down that process.

```bash
bash scripts/dev.sh run python scripts/inkling.py smoke --gpu-layers 99 --ctx-size 2048 --token-check
```

To serve the model interactively, start it in a WSL terminal. Its local API is at `http://127.0.0.1:18767/v1`. Use Ctrl-C in that terminal to release the GPU.

```bash
bash scripts/dev.sh run python scripts/inkling.py serve --gpu-layers 99 --ctx-size 2048
```

For a terminal-independent session, run the following from the project root. Stop this unit before measuring cold startup or running the native throughput benchmark.

```bash
systemd-run --user --collect --unit=anpm-inkling --working-directory="$PWD" \
  /bin/bash "$PWD/scripts/dev.sh" run python scripts/inkling.py serve --gpu-layers 99 --ctx-size 2048
curl -fsS http://127.0.0.1:18767/health
systemctl --user stop anpm-inkling
```

## Reproducing the control

The original source checkout is `~/.local/share/anpm/src/llama.cpp`. It is pinned to upstream `b12622` at `19bc41dbb41e858eebc269b49ccdec1f0d28880c`. A local branch named `codex/anpm-hybrid` marks the starting point for inference changes. Compare each experiment to the original revision and preserve its diff with the result.

```bash
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cuda
bash scripts/dev.sh run python scripts/bench-inkling.py --output /tmp/anpm-baseline-new.json
```

On this machine the verified weights are already available at `~/.local/share/anpm/models/Inkling-2-Mini-8GB-32K.gguf`. On a fresh machine, place the published GGUF there and verify its hash. The launcher accepts `--model` and `--server` for alternative local paths.

```bash
cd ~/.local/share/anpm/models
echo 'b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699  Inkling-2-Mini-8GB-32K.gguf' | sha256sum --check
```

## Research record

- [Research log](docs/research-log.md) records the owner's hypothesis, engineering decisions and observed results by date.
- [Engine selection](docs/engine-research.md) records the model and quantization provenance, runtime alternatives and the state that matters for loop-aware experiments.
- [Research context](docs/research-context.md) connects prior work to falsifiable comparisons, controls and acceptance criteria.
- [Experiment records](docs/experiments/) hold the raw measurements. [The original handover](docs/HANDOVER.md) preserves the starting proposal.
