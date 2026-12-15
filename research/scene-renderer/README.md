# Render a model-written Three.js scene

The scene renderer is a WSL research module shared by the inference modes. The inference harness supplies a module as text. A separate, disposable Chromium job produces a PNG. The harness supplies Three.js, the canvas, rendering settings and image checks. The model chooses geometry, materials, camera, lights, placement and procedural textures. There is no scene library or exemplar in the prompt.

```mermaid
flowchart TD
    P[Scene description and canvas dimensions] --> M{Inference mode}
    M -->|Inkling only| I[Inkling writes createScene]
    M -->|ANPM enabled or ANPM only| B[Check admitted template and color ports]
    B -->|Template differs| T[Parse supported studio wording and compare all typed constraints]
    B -->|Unique template match| A[Bind colors to material IDs and emit Three.js]
    T -->|One equivalent graph| A
    T -->|Miss in enabled mode| I
    T -->|Miss in local-only mode| D[Report reason for deferral]
    I --> R[Shared isolated WebGL2 renderer]
    A --> R
    R --> O[New PNG and measured renderer receipt]
    O -->|Completed teacher fallback only| C[Compile supported Three.js operations and ground editable ports]
    C --> Q[Render the reconstructed graph in a second isolated job]
    Q -->|Teacher pixels and scene statistics agree| S[Publish scene operands and admit contract]
    Q -->|Mismatch| H[Keep observed teacher output and withhold lesson]
    S -. available on future requests .-> B
```

## Install and build in WSL

From `/home/david/projects/anpm` in Ubuntu-20.04:

```bash
cd research/scene-renderer
bash setup.sh
PATH="$PWD/.toolchain/node/bin:$PATH" npm run build
cd ../..
```

The bootstrap installs Node 26.15.0 LTS, npm 11.21.3, Playwright 1.66.0, matching Chrome for Testing headless shell 160.0.8195.19, Three.js 0.187.0, Vite 8.4.2 and pngjs 7.0.0 in the module. Archives have pinned SHA-256 values, and npm uses the checked-in lockfile. Vite builds the trusted viewer. A model module is first imported only in the jailed browser worker. Build-time downloads are the only external dependencies. This Ubuntu 20.04 host is outside Playwright’s current supported Linux targets. The pinned Linux x64 binaries were tested on this machine. [Node release status](https://nodejs.org/en/about/previous-releases) · [Playwright browser versioning](https://playwright.dev/docs/browsers) · [Three.js WebGL2 renderer](https://threejs.org/docs/pages/WebGLRenderer.html)

## Generate a new image

Start the usual local Inkling service if needed. Choose a new output directory per run:

```bash
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh run python research/scene-renderer/generate.py \
  --mode inkling-only --out /tmp/anpm-scene-control \
  --prompt "A blue sphere standing inside an upright orange ring."
bash scripts/dev.sh run python research/scene-renderer/generate.py \
  --mode anpm-enabled --out /tmp/anpm-scene-composition \
  --prompt "A blue sphere standing inside an upright orange ring."
```

The second mode uses the growing ANPM. On a miss it asks Inkling and, after a successful render, automatically tests whether its numerical scene graph reproduces the teacher image. A compatible later request emits fresh JavaScript and goes through the same isolated renderer. Use `--mode anpm-only` to disable the teacher and observe deferral (exit status 2) if a request exceeds the learned scope. Use `--mode inkling-only` for a bypass that never admits a lesson. Supply `--store DIRECTORY` for an isolated study. An ANPM-only answer, hybrid answer or teacher fallback goes to the same renderer; `inference.json` records which route actually answered. The program also retains the exact request, visible response, source and its SHA-256. `renderer.json` records scene statistics, wall time, GL device identity, image checks and failure details. Each successful run writes `scene.png`.

The model contract is a synchronous ES module export:

```js
export function createScene(THREE) {
    // Construct the scene and camera here.
    return { scene, camera };
}
```

This worker supports local procedural canvas textures through OffscreenCanvas, including a canvas-only compatibility implementation of document.createElement. The renderer enables shadows and requests antialiasing. The model still has to position lights and mark the relevant objects to cast and receive shadows. Only visible responses are rendered. A single outer Markdown fence can be removed, with that operation recorded. Truncation, invalid JavaScript, wrong return types, JS/GL errors and uniform output produce failure records.

For code generation, the harness opens Inkling’s visible answer channel with a single newline. The newline supplies no JavaScript tokens. With Auto, the harness reads the server’s per-slot context, applies its chat template to the actual messages, counts prompt tokens and leaves eight positions for framing. An explicit `--max-tokens` sets a lower ceiling. Each teacher receipt records the context size, prompt count, completion ceiling and sampled tokens. Local graph hits skip these server queries. Ordinary desktop requests retain their usual decoding settings. With `--source-only` the module can be inspected before rendering.

## How a reworded scene selects a graph

Serving first tries the admitted material template. If wording differs, the studio binder parses the entire supported two-object request and compares object identity, size, orientation, surface, directional relationships, viewpoint, visible opening, shadows and background against the admitted description. Matching color inputs bind to unique material IDs from the compiled graph. The request trace records the binding method. A miss defers in ANPM-only mode or asks Inkling in enabled mode. [Measured routes and rendered comparisons](../../docs/experiments/2026-12-12-scene-router-transfer/evaluation.json)

A separate offline pilot asked Inkling to label relation phrases for a synthetic cone-and-box scene, then evaluated candidate selection and whole-phrase verification on held-out prompts. Its supervised rules are confined to the pilot. The running studio binder uses the typed checks above. [Teacher calls, errors and held-out results](../../docs/experiments/2026-12-12-scene-router-transfer/teacher-pilot/README.md)

## Render an existing module without a model

```bash
mkdir /tmp/anpm-scene-render
python3 research/scene-renderer/sandbox.py --scene /path/to/scene.mjs --out /tmp/anpm-scene-render
python3 research/scene-renderer/sandbox.py --probe --backend hardware
```

The default is 1024 × 768 on software WebGL2. Use `--width` and `--height` within the axis and pixel limits. Hardware is opt-in. A trusted probe checks the actual device first. If it cannot prove hardware acceleration, the launcher starts a separate software-only job. GPU memory is outside the Linux system-memory cap when hardware is enabled. [Isolation, resource limits and tests](ISOLATION.md)

## Verification

From the module directory, `python3 -m unittest discover -s tests -p 'test_renderer.py'` exercises the real browser and `python3 -m unittest discover -s tests -p 'test_sandbox.py'` checks the OS boundary. Run render jobs sequentially. The launcher uses an exclusive render lock to limit resource contention. [Measured Inkling and ANPM experiment](../../docs/experiments/2026-12-12-scene-rendering/README.md)

## Static scene pathway format

`scene_program.compile_scene` reads teacher source as inert text using the locally pinned Rolldown JavaScript parser. A bounded interpreter lowers supported AST operations to the ASG1 instruction graph. It records constructors, numerical parameters, material options, object ownership and ordered mutations. Literal ascending integer loops expand into individually addressable nodes. The returned scene and camera reference their constructed components.

The binary begins with `ASG`, version byte 1 and a little-endian instruction count. Each instruction carries a one-byte opcode, argument count, the optional source object identifier, and typed arguments. Object references are unsigned 16-bit IDs. Numbers use bytes, signed 32-bit integers or binary64 according to the represented value. Material options use enumerated keys. A CRC32 guards the payload. The decoder checks all types, references, resources and output contracts before emission. The checksum detects damage; evidence identity and admission live in the surrounding pathway store.

`material_meshes` reports one color port per reachable mesh with its geometry and material node IDs. A shared material appears in every owning mesh row. `emit_scene` accepts a mapping from admitted material IDs to unsigned 24-bit sRGB colors and emits a deterministic Three.js ES module. Only the renderer executes that module. An unmodified port preserves the original material. Changing a shared material affects every mesh referring to it.

The supported subset includes common mesh geometries, basic/standard/Lambert/Phong materials, directional/hemisphere/point/ambient lights, cameras, scene hierarchies, transformations and selected shadow settings. The compiler rejects dynamic property lookup outside bounded numeric arrays, random values, arbitrary functions, external resources, unbounded iteration, custom geometry, shaders and textures. An unsupported scene may still render through the ordinary isolated teacher route. No geometry or camera layout is supplied by the compiler.

To check both recovery and pixel fidelity for the original studio and lighthouse at 1024 × 768, run from the repository root:

```bash
ANPM_SCENE_RENDER_VERIFY=1 python3 -m unittest discover -v \
  -s research/scene-renderer/tests -p test_scene_program.py
```


## Use it from the desktop

Open **Inference → Render image…** in the native WSLg console. Select a study example or edit a scene description, choose the inference mode, then render. The dialog shows the resulting image, the route that supplied the scene, the changed material IDs, time spent generating scene code, time spent rendering the PNG, and any separate qualification time. By default the personal store contains the verified studio and lighthouse graphs. **Experiments → 20 · Compiled scene pathways** contains measured comparisons and actual PNGs. [Frozen experiment and reproduction](../../docs/experiments/2026-12-12-scene-pathways/README.md)

In **Memory → Image graphs**, select a saved scene by name and graph ID. Both 2D and 3D expose the decoded construction program. Filter by **Materials**, choose a node, then use **Follow edge** to see which mesh consumes it. **Neighbors only** focuses on that node's immediate dependencies. After rendering from personal ANPM, **Show graph in Memory** opens the exact selected scene. For a one-graph transfer test, the renderer's **ANPM only · original studio** mode uses the original study checkpoint. [Native render-to-memory verification](../../docs/experiments/2026-12-12-scene-router-transfer/render-to-memory.json)

An admitted scene includes packed operations, operands, routing data and a contract record. Its admission proof refers to Inkling's completed output and matching original and reconstructed image hashes. Rendering always rebuilds the scene. PNGs, generated JS, detailed traces and source module receipts in experiment folders are inspectable assets. They remain independent of the executable operand bank. The experiment uses fixed canvas dimensions; unsupported camera, layout, resource or phrasing changes may defer. Runtime material binding uses a restricted color vocabulary and hex RGB. The compiler learns the actual material, camera, geometry and operations from the supplied teacher scene.

A repeated prompt can still reach Inkling if the previous teacher generated a PNG but its graph failed admission. Run details exposes both decisions. A named color is checked against the owning material in the teacher program. Violet includes blue-violet and light red-violet tones. Explicit hex constraints require the exact RGB value. On an admitted repeat, ANPM preserves the original material value and builds a fresh scene for the renderer. [Identical-repeat investigation, material controls and PNG evidence](../../docs/experiments/2026-12-12-repeated-violet-scene/README.md)

For a detailed scene without editable materials, the compiler can lower bounded helpers, loops and supported mesh operations into a fixed numerical composition. Its recorded binding covers the observed request. Independent pixel reconstruction is required before the graph can serve it. The floating-island study also tested whether the requested objects were actually visible and recorded the human review used in the accepted revision. [Island study, images and timing](../../docs/experiments/2026-12-12-floating-island/README.md)

## Edit the previous scene in a conversation

Generate a red house, then ask **make it blue** in the same conversation. The desktop displays the parent revision, selected mesh, owning material, teaching scope and renderer timings. The CLI accepts `--conversation-id` on each turn and `--parent-run` pointing to the previous turn's output directory. The resulting revision retains other material overrides. A new conversation starts with an empty scene reference.

After successful teacher generation, a supported subject can learn its primary exterior color port from two Inkling observations and a source-level image intervention. A second structurally different scene must pass a preregistered target and preservation challenge to promote the relation. The compact serving record contains scene-specific node IDs. Photographs, shared materials and additional edit operations require separate grounding. [Teacher calls, node connections, original images and matched comparisons](../../docs/experiments/2026-12-13-conversational-recolor/README.md)
