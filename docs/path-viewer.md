# Archived WSL browser observer

This observer was used before native engine integration. The current application uses WSLg desktop widgets and receives native llama.cpp events. [Current desktop and experiment](experiments/2026-12-06-native-path/README.md)

Open [the local path viewer](http://localhost:18768) while the WSL service is running. The timeline shows the route at the selected event. Select a trace to inspect it, drag the event slider or use Back, Next and Play to move through it. A token event with source and destination node IDs marks the edge actually traversed. Click a node to inspect its incoming token, connections, stop condition and reported resume capability. The diagram includes the full recorded topology so you can see where a branch goes before stepping into it.

| Action | What the viewer observes |
| --- | --- |
| Run Inkling | Submits the prompt to the local, date-grounded Inkling chat server. Shows the neural route while the request runs. The server returns the raw sampled IDs together at completion, along with their native stop reason and visible answer. |
| Walk captured path | Follows the linked tokens from the selected completed Inkling recording inside the viewer. Builds one root and one successor per sampled ID. The response panel reproduces the visible text captured during the original run. Selecting a recording by ID permits inspecting its graph without matching a new prompt. This mode has no neural checkpoint. |
| Open demo | Opens an illustrative trace with five graph hits, a miss and an Inkling fallback. Its IDs and stop rule belong to the fixture. Select the miss in the event log or step through it to see the route change. |

The viewer uses a Python standard-library HTTP service and a browser-rendered SVG graph. Its UI and API bind to WSL loopback. There are no external runtime assets. The viewer retains up to 16 traces in memory and evicts the oldest closed trace first. It starts with empty history. A future native ANPM engine can send its own events to the same display.

## Run locally

Start the two commands from the WSL checkout in separate terminals. The viewer can load demonstrations and imported traces with the model offline.

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/inkling.py serve
```

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/path_viewer.py
```

For this milestone the services were started as user units. Use `systemctl --user status anpm-path-viewer anpm-inkling` to check them. Use `systemctl --user stop anpm-path-viewer anpm-inkling` to stop these two units and release the model's GPU allocation.

## Reopen the recorded date path

The [December 6 capture](experiments/2026-12-06-path-viewer-date.json) contains the sampled IDs, vocabulary pieces, positions, parsed answer and native finish reason. From the repository root, import it into a running viewer, select the imported trace and choose **Walk captured path**.

```bash
curl --noproxy '*' -fsS -H 'Content-Type: application/json' \
  --data-binary @docs/experiments/2026-12-06-path-viewer-date.json \
  http://127.0.0.1:18768/api/import
```

## Connect a trace producer

Post a JSON object containing `label` and `prompt` to `/api/runs` to receive a run `id`. Post each event as one JSON object to `/api/runs/{id}/events`. Alternatively, post a completed object with `label`, `prompt` and an ordered `events` array to `/api/import`. Producer-supplied traces appear as imported. The following example shows an observed graph transition followed by a miss.

```json
[
  {"kind":"node","node_id":"p","label":"Prompt","resume":"prefix"},
  {"kind":"node","node_id":"q","label":"After the space","resume":"prefix"},
  {"kind":"edge","from_id":"p","to_id":"q","token_id":220,"piece":" "},
  {"kind":"route","route":"anpm"},
  {"kind":"token","route":"anpm","from_id":"p","to_id":"q","token_id":220,"piece":" "},
  {"kind":"miss","node_id":"q","reason":"No eligible next edge"},
  {"kind":"route","route":"inkling","reason":"Rebuild from the known prefix"},
  {"kind":"finish","reason":"limit"}
]
```

Declare nodes before their edges, and edges before reporting a traversal. Use a `text` event for visible output, a `finish` event for the stopping rule, or an `error` event for failure. A terminal node update includes `terminal: true` and a `finish_reason`. A trace that ends at its token budget can finish with an open graph node. Use `resume: "prefix"` only when a producer can rebuild the model state from exact inputs. Use `"checkpoint"` only when a compatible neural checkpoint is available. Viewer receipt times describe event delivery. Native model execution times require engine instrumentation.

The Inference page keeps its **Tokens per second** strip immediately below **Trace**, including before the first prompt and after **New request**. A dash marks a pending measurement. **Visible answer / wall** counts the displayed answer using the Inkling tokenizer for all routes. **Inkling decode** and **Prefill** measure the transformer when it is used. [Idle window](experiments/2026-12-12-graph-cost-and-meter/inference-idle-1280.png) · [Meter definitions](experiments/2026-12-12-automatic-sleep/viewer-meter.md)
