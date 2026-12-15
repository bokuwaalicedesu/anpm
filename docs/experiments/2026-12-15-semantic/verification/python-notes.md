# Isolated regression sweep

The [final sweep](final-python.log) ran **884 tests in 176 fresh interpreters with zero skips and zero failed modules**, after the graph-key compatibility repair. The [prior integrated run](integrated-python.log) also passed 884. Both used the same commands below with the 169-record study base as FIXTURE and ANPM_TEST_SEMANTIC_MODEL set to the local active bundle on the sweep itself. Earlier totals below are intermediate and overlap.

## Earlier environment and failure diagnosis

The completed [fresh-interpreter sweep](python.log) reported **176 modules, 882 tests, one skip and zero failures**. The optional local-model case was rerun in the [four-test semantic desktop module](python-semantic-model.log) using the installed CPU model. All four passed, including the actual two-turn clarification through the native desktop entry point. Those four include three already passed tests. The distinct count remains 882. The run used model SHA-256 ec22d050be186b3f8baf5c85b9e7b56ca21e7d24b5e1d410b4cd8aa0f6668e8e.

The [initial attempt](initial-python.log) exposed three failures in the archived visual verification suite, an import error while the desktop entry point was being replaced and a failing restart test. A fresh HOME hid the pinned OCR binary. Mapping the local binary into the test cache restored [5/5](python-ocr-rerun.log) visual checks. Supplying the local Inkling data directory enabled [5/5](python-test_output_tokens.log) tokenizer tests. The restart test previously mocked a Python teacher, while the desktop now uses the C++ callback. Changing only that test's injected teacher boundary restored [3/3](python-test_persistent_desktop.log), including a fresh process reading the learned record with no teacher call. The original local-reuse and answer assertions still run. The failed [intermediate desktop run](python-desktop-rerun.log) is retained.

An intermediate sweep stopped following module 115 and produced no exit summary. A subsequent run under a dedicated tmux server completed cleanly. The extra redundant full rerun with the model explicitly enabled was deliberately interrupted at 63 modules to preserve RAM headroom for a separate teacher control. Neither incomplete attempt is counted. The full run and the model-enabled targeted rerun above provide the reported evidence.

## Reproduce

Run from the WSL checkout. Point FIXTURE to the disposable eval-after copy from the previous race study. The tests use fresh processes, an isolated HOME, a copy of the research snapshot and a dedicated network namespace with only loopback enabled. The setup exposes the local compiler environment, OCR binaries and frozen tokenizer. No personal store is passed to the tests.

~~~bash
set -euo pipefail
: "${FIXTURE:?supply the prior eval-after path}"
scratch=$(mktemp -d)
mkdir -p "$scratch/.local/state/anpm" "$scratch/.cache/anpm"
cp -a "$FIXTURE" "$scratch/.local/state/anpm/pathways"
ln -s "$HOME/.cache/anpm/ocr" "$scratch/.cache/anpm/ocr"
isolated=(env ANPM_ENGINE_DIR="$HOME/.local/share/anpm" HOME="$scratch"
  XDG_STATE_HOME="$scratch/.local/state" ANPM_STATE_DIR="$HOME/.cache/anpm/20a8e6a8079f"
  XDG_CACHE_HOME="$scratch/.cache" PYTHONPATH="$PWD/scripts:$PWD/tests" OPENBLAS_NUM_THREADS=1)
bash scripts/dev.sh run "${isolated[@]}" unshare -Urn bash -c \
  'ip link set lo up && exec python docs/verification/2026-12-15-handoff/tests/sweep.py "$1"' _ "$scratch/sweep.log"
bash scripts/dev.sh run "${isolated[@]}" ANPM_TEST_SEMANTIC_MODEL="$HOME/.cache/anpm/semantic-v1/active.lsm" \
  unshare -Urn bash -c 'ip link set lo up && exec python -m unittest -v tests.test_semantic_desktop'
~~~
