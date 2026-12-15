"""Prepare inspector rows from the archived MoC benchmark, independent of the active trace."""

import json


METHODS = {
    "compose": "MoC composer",
    "whole": "Whole plans only",
    "direct": "Fixed calendar executor",
    "rules": "Lexical rules",
    "exact": "Exact answer lookup",
    "nearest_whole": "Nearest whole answer",
    "encoder": "Quantized encoder",
}


def study_rows(folder):
    with (folder / "frozen-graph.json").open(encoding="utf-8") as f:
        graph = json.load(f)
    rows = []
    paired = graph["paired_summary"]

    def ratio(fraction):
        return f"{fraction:.2%}" if fraction is not None else "Unavailable"

    rows.append(
        {
            "title": "Native row avoidance",
            "score": ratio(paired["inkling_row_avoidance"]),
            "n": paired["n"],
            "source": "frozen-graph.json",
            "fields": [
                (
                    "Paired experiment",
                    f"{paired['n']} requests · {paired['n_fallback']} fell back to Inkling.",
                ),
                (
                    "Ordinary / hybrid Inkling positions",
                    f"{paired['ordinary_all_rows']:,} / {paired['hybrid_inkling_all_rows']:,}",
                ),
                ("Inkling position avoidance", ratio(paired["inkling_row_avoidance"])),
                (
                    "Neural-operation NCAR",
                    paired["neural_op_ncar"] if paired["neural_op_ncar"] is not None else "Unavailable",
                ),
                ("Interpretation", paired["ncar_note"]),
                ("By type of position", paired["rows"]),
                (
                    "Median latency, ordinary / hybrid",
                    f"{paired['ordinary_full_wall']['median_ms']:,.2f} / {paired['hybrid_full_wall']['median_ms']:,.2f} ms",
                ),
            ],
            "raw": paired,
        }
    )

    methods = dict(graph["summary"])
    warm = dict(graph.get("warm_summary", {}))
    encoder_file = folder / "encoder.json"
    encoder = None
    if encoder_file.is_file():
        with encoder_file.open(encoding="utf-8") as f:
            encoder = json.load(f)
        methods["encoder"] = encoder["summary"]
        warm["encoder"] = {"median_ms": encoder["median_ms"], "p95_ms": encoder["p95_ms"]}

    for method, splits in methods.items():
        h = splits["heldout"]
        numerator = h.get("graph_correct", h.get("correct_graph"))
        score = f"{numerator}/{h['n']}"
        fields = [
            (
                "Held-out composition",
                f"{score} correct from memory · {h['accepted']} accepted · "
                f"{h.get('wrong_accepts', h.get('wrong_accept'))} wrong among accepted",
            ),
            ("Whole study", f"{splits['all']['n']} requests · {splits['all']['accepted']} accepted"),
        ]
        if warm.get(method):
            fields.append(
                (
                    "Warm local method latency",
                    f"median {warm[method]['median_ms']:.4f} ms · p95 {warm[method]['p95_ms']:.4f} ms",
                )
            )
        if method == "encoder" and encoder:
            fields.extend(
                [
                    ("Encoder study design", encoder["study"]),
                    ("Parameter bytes", encoder["encoder_parameter_bytes"]),
                ]
            )
        fields.extend((f"{k.capitalize()} cases", v) for k, v in splits.items())
        rows.append(
            {
                "title": METHODS.get(method, method),
                "score": score,
                "n": h["n"],
                "source": "encoder.json" if method == "encoder" else "frozen-graph.json",
                "fields": fields,
                "raw": splits,
            }
        )
    return rows
