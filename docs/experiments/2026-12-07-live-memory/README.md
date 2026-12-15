# Watch a percentage pathway form and execute

Open the native WSL desktop, choose **Memory**, then **New isolated experiment** (originally **New empty session**). This creates a new durable store and sets the view to 3D. Earlier sessions retain their pathways and remain available from **Source**. Both example questions are editable.

1. Ask “A tank held 200 litres and increased by 10 percent. What is the new volume?” The empty store routes the question to Inkling. The teacher returns 220 litres and a worked equation. The display waits until the numerical proof succeeds and the admission returns before it reveals the new nodes.
2. Ask “A container started with 60 kg and grew by 17.5 percent. Give the new weight.” The same contract binds a different quantity, percentage and unit. The graph reads 60, 17.5 and 100, divides to produce 0.175, multiplies to produce 10.5 and adds to produce **70.5 kg**. The arrows show how the starting value feeds both multiplication and addition.
3. Select an illuminated node to inspect its ordered operands and recorded result. The **Live request** inspector lists the engine, final answer and measured request time. The display spaces out the actual operation events to make each step readable. This visual duration is separate from compute latency.
4. Select **2D** for the flat graph. Wheel over a point to zoom around it or use the **−** and **+** controls. Scrollbars pan the diagram. **Fit view** frames the full selected graph.

A direct integration run on an empty isolated store took 6,532.95 ms on the teacher request and 0.342 ms on the graph request, with the same prompts as the viewer. Every graph operation in the second request emitted its value and the engine skipped Inkling. This run had request history disabled; new pathway admission used the default immediate checkpoint. It is one demonstration, and the separate repeated measurements quantify latency. [Raw stage events and records](two-requests.json) · [Repeated latency measurements](../2026-12-07-pathway-latency/report.md)

## Three requests in the native desktop

All three requests below ran in one fresh WSLg session on the local RTX 4070. The desktop measured the full serving call, including router work and any pathway admission. It recorded a separate time for saving the diagnostic trace. The 235 ms between displayed nodes lets a person follow a computation that finishes within one millisecond.

| Request | Answering route | Answer | Request time | Trace export | Inkling prompt + decode positions |
| --- | --- | --- | ---: | ---: | ---: |
| Increase 200 litres by 10% | ANPM miss → Inkling + pathway learning | 220 litres | 7,599.42 ms | 8.50 ms | 163 + 330 |
| Grow 60 kg by 17.5% | ANPM only | 70.5 kg | 0.598 ms | 6.99 ms | 0 + 0 |
| After losing 15% of 240 litres, “what is the amount?” | ANPM → Inkling fallback | Inkling interpreted the request as amount remaining and answered 204 litres | 10,034.90 ms | 6.67 ms | 162 + 551 |

The first admission grew the store from 408 to 1,845 bytes of owned pathway RAM and wrote a 964-byte checkpoint. The graph contains six numerical nodes and six operand edges. The 3D display also shows the percentage concept and the admitted procedure. The next two requests left the store at 1,845 bytes. The ambiguous prompt could refer to either the 36 litres lost or the 204 litres remaining. The binder deferred and the store admitted no new pathway.

[Measured desktop run](ui-run.json) · [Empty session](empty.png) · [Node formation](forming.png) · [Executing with new inputs](executing.png) · [Completed graph answer](reused.png) · [Ambiguous request](fallback.png)
