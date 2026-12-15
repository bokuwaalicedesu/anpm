# Native scenes and verified edits

## Research question

Can the desktop retire its Python image controller while retaining previously learned scene graphs, per-conversation edits, independent verification, teacher feedback and rendering isolation?

## Scope of the change

The desktop dialog launches `anpm-scene`. It passes the chosen mode, prompt, session and prior asset directory. The selected scene route no longer starts `generate.py`. In the tests the native child has an empty interpreter search path and a deliberately nonexistent `PYTHONHOME`. The Python test runner supplies fixtures and grades outputs. The normal image path works without that runner.

1. `src/scene_main.cpp` invokes the existing native scene lookup. In local-only mode a miss returns a deferral with zero teacher positions. Enabled mode uses the instrumented Inkling control transport on a miss. Teacher-only mode bypasses lookup and admission. The generation contract remains a Three.js module exporting `createScene(THREE)`.
2. `src/scene_jail.cpp` and `src/scene_render.cpp` own the subprocess lifecycle and limits. Isolated Node processes run either an inert JavaScript parser or the existing Three.js and Chromium renderer. They receive selected job data over pipes, a clean environment, a temporary root and only the mounted rendering dependencies. The renderer uses a private network namespace, restricted sockets, seccomp, no retained capabilities and CPU, memory, file, task and wall limits. Software WebGL is the default. A requested hardware backend is probed and may fall back to software. Hardware acceleration was not tested.
3. `src/scene_lower.cpp` lowers the supported static JavaScript subset into ordered instructions. `src/scene_backend.inc` reuses the native ASG1 codec in `src/oven_scene.cpp`. The teacher render and a separately emitted graph must agree on the PNG digest, scene statistics, backend and Three.js revision before a lesson can be admitted. Unsupported JavaScript may render successfully while remaining ineligible for reuse.
4. `src/scene_revision.cpp` verifies graph markers, digest-bound parent revisions, session identity, dimensions, material ownership and the allowed overrides. A qualified teacher proposal for a principal surface requires two distinct choices, one from the mesh inventory and one from the original source. A controlled color change must alter the original image and produce identical PNGs through both source and graph interventions. The checked SPT1 record and claim stay in the existing store. Existing active roles can be reused after process restart.
5. `src/scene_review.inc` is invoked through the native router worker after the foreground observation is durably queued. The verifier independently rechecks the evidence, rebinds a requested material across distinct graphs and probes for an incorrect object or additional change. Preserved-object wording also needs a second authorized graph with separate paint and protected ports. Role reversal, conditionality, extra edits and a modified protected object are controls. Candidate paraphrases pass through the same input checks before nomination. The worker uses the existing nomination receipts, publication and conflict handling. It cannot promote a rule from an arbitrary rendered image alone.

The desktop still presents scenes and receipts through Python. The historical Python research drivers stay available for reproducibility. The pinned external parser and renderer use JavaScript. The new controller does not include an unrestricted JavaScript-to-ASG1 compiler, and the verified role machinery currently targets single diffuse color edits. Generic novel visual concepts outside that contract can still defer.

## Evidence

| Check | Observed result |
| --- | --- |
| Archived studio module through isolated parser, compiler and independent renderer | 51 instructions, 788 ASG1 bytes. Original and reconstructed 1024 × 768 PNGs were byte-identical. |
| Archived red house then “Make it blue.” | Both answers came from the same graph with zero teacher positions. Only material 13 was overridden. |
| Frozen panel across two distinct input scenes | 8 of 8 edits produced byte-identical source modules and byte-identical PNGs versus the archived reference. All 12 controls deferred. All 20 requests used zero teacher positions. |
| Latency in that panel | Median successful edit receipt 23.77 ms. Median software rendering 1,009.80 ms. Median deferral 14.51 ms. One request per case. |
| Additional native process measurement | Two warm-ups followed by 20 source-only invocations alternating the two parents. Median internal timing 35.78 ms, launch through process exit 61.04 ms, median process peak RSS 15,232 KiB. |
| Historical worker review | Two successful promotion tests reproduced the archived rules. An incorrect alternate-object vote and tampered revisions were withheld. |
| Native desktop presentation | Seven dialog and receipt checks passed, including mode, token ceiling and direct native executable selection. |

The CLI receipt includes revision and file checks, store opening, binding and source creation. It excludes process startup and the separate Chromium render. The source-only RSS samples use Linux `wait4` on a fresh CLI process per call and include shared library pages and loader overhead. They measure neither a persistent memory delta nor browser RAM. The separate runs reflect different host load. Neither is a performance comparison against live teacher inference.

[Environment](environment.json) · [Studio reconstruction](studio-compile.json) · [Renderer receipt](studio-renderer.json) · [House revisions](house.json) · [All panel outcomes](frozen-panel.json) · [Process measurements](source-only-measurements.json) · [Worker checks](worker-tests.log) · [Desktop checks](desktop-tests.log)

[Red house](assets/red.png) · [Same house in blue](assets/blue.png) · [First protected edit](assets/scene-0-preserved.png) · [Second protected edit](assets/scene-1-preserved.png)

## Migration failures and fixes

The isolated validation checkpoint initially returned no named paint roles. The default automatic router policy only recognizes the configured growing store. A copied test checkpoint must use `ANPM_ROUTER_TEACHING=manual` or be selected as the test checkpoint. An invalid mode such as `1` is rejected. The frozen recheck used manual mode, the previously published test bank and both historical parent artifacts. No new wording was fitted to the evaluation panel.

The WSL user service bus was absent during verification. The normal launcher requires a functioning user service manager. I ran isolated checks in a one-off transient system service under the ordinary user identity and left unrelated services alone. The worker checks that its actual cgroup belongs to the supplied service, with exactly 1 GiB RAM, zero swap and a 192-task limit. A false service name fails before execution. The outer service used `NoNewPrivileges`, `KillMode=control-group` and a 100-second suite lifetime. Each native renderer retained its own 25-second limit, two CPU affinity, 128 MiB scratch and 64 MiB shared memory.

During simultaneous builds the 10% Windows memory floor refused two local fixture calls at 7.72% and 7.62% available. Both had succeeded individually. The guard stayed enabled. These are resource refusals, separate from the 12 semantic controls.

## Reproduction and resumption

Build `anpm-scene` using the checkout's configured Release directory. This also builds `anpm-scene-jail`. Install the pinned renderer toolchain as documented in `research/scene-renderer`. The complete panel needs the frozen checkpoint corpus containing both historical scene IDs. All tests work on scratch copies and leave the source checkpoints untouched.

```sh
python -m unittest discover -s tests -p test_scene_desktop.py -v
python tests/test_scene_worker.py -v
ANPM_TEST_SCENE_RENDER=1 \
ANPM_TEST_SCENE_PANEL="$HOME/.cache/anpm/semantic/study/base" \
python tests/test_scene_native.py -v
```

The CLI fixture server binds exclusively to loopback. It returns the published Inkling scene module and controlled mesh and source-color nominations. The worker tests feed original vote labels to the native callback while recomputing the validation and promotion decisions. No live teacher inference, fresh model training or user-store mutation was part of this migration test. Fresh language generalization and teacher quality still require a live evaluation. The personal user manager issue must be resolved before claiming a successful click-through in this WSL session.

### Repeating the WSL check when the user bus is absent

The full suite contains eleven native CLI checks. The concurrent-build run completed nine, and the two guarded cases passed in separate runs before that stop. The [sequential Release rerun](native-final.log) passed all 11 together in 23.900 s after the concurrent build finished. The command below uses a transient service for this test only. The service runs as the normal WSL user. The WSL interop socket is needed by the host memory check. The jailed rendering process never inherits it.

```powershell
wsl.exe -d Ubuntu-20.04 -u root --cd /home/david/projects/anpm -- /usr/bin/systemd-run --quiet --collect --pipe --wait --unit=anpm-scene-validation-final1 --uid=1000 --gid=1000 -p Type=exec -p KillMode=control-group -p TimeoutStopSec=1 -p RuntimeMaxSec=100 -p MemoryMax=1073741824 -p MemorySwapMax=0 -p TasksMax=192 -p NoNewPrivileges=yes -p LimitCORE=0 --working-directory=/home/david/projects/anpm /usr/bin/env -i HOME=/home/david PATH=/usr/bin:/bin LANG=C.UTF-8 ANPM_SCENE_CONTAINER=anpm-scene-validation-final1 WSL_INTEROP=/run/WSL/1_interop ANPM_TEST_SCENE_RENDER=1 ANPM_TEST_SCENE_PANEL=/home/david/.cache/anpm/semantic/study/base /home/david/.cache/anpm/20a8e6a8079f/venv/bin/python tests/test_scene_native.py -v
```

