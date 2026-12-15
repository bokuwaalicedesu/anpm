# Reading the race study in the native desktop

In **Experiments** choose **37 · Race results and qualifying**, then **Race results · Evidence by stage**. Select a row in **Overview** to read the prompt beside the actual response. Bold names and highlighted clauses mark character ranges observed by the reader. Underlined words establish the event stage. The inspector explains why the placings belong together and which round supports the answer.

The three filters distinguish a requested result, a qualifying-only report and a disconnected deferral. The qualifying-only trace retains the preliminary placings and leaves the final winner unresolved. Each evaluation row has a separate grade so a cautious deferral on an answerable question stays visible as a miss. **Paired timings** shows the same offline question before and after teaching. In **Race results · Inkling and ANPM timings**, **Paired timings** compares Inkling alone with the local decision and any measured online fallback.

In **Inference**, select **Join the reported positions and select the requested result** in the stage list after a successful race request. Open **Memory** to inspect its two records and their typed dendrite. Recorded participants and their placing travel over the connection. Training words are visible on the reader's question, placing and stage nodes.

From the Linux checkout, open the study with:

```sh
bash scripts/dev.sh run python scripts/path_desktop.py --study event-scope
```

The experiments are read-only views of the persisted grading and timing receipts. To reproduce the native UI check, publish the receipts first with `desktop/publish.py`, then run `desktop/verify.py /path/to/learned/store` in a disconnected Linux network namespace with the repository's Python environment. The verifier uses a temporary copy of that store and saves screenshots alongside its checks.
