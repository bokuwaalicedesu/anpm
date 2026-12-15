"""Load desktop experiment records from the WSL checkout. No inference is requested."""

from dataclasses import dataclass, field
import json
from moc_study_catalog import DESIGNS, GUIDES
from moc_plan_inspector import PLANNER_REPORT, SLEEP_REPORT, load_planner, load_sleep
from moc_phrase_view import PHRASE_REPORT, load_phrases
import moc_consolidation_view as direct_view
from moc_nomination_view import NOMINATION_REPORT, load_nomination
from moc_execution_routes import (NAMES, observation, pair_observations, primers, recover_percentage_pairs, trace_label)
from pathlib import Path


DEFAULT_ARCHIVE = Path(__file__).resolve().parents[1] / "docs" / "experiments"
SCHEMA = "anpm.desktop-study.v1"
SUBTASK_REPORT = "2026-12-12-subtask-learning/results.json"
WARM_CONTROL_REPORT = "2026-12-12-fallback-audit/benchmark.json"


@dataclass
class Study:
    folder: Path
    title: str
    description: str
    metrics: list = field(default_factory=list)
    cases: list = field(default_factory=list)
    method: list = field(default_factory=list)
    sources: list = field(default_factory=list)

    iteration: str = "unassigned"
    overview: dict = field(default_factory=dict)
    arm_names: tuple = ("Reference", "Comparison")
    pairs: list = field(default_factory=list)
    inspection: dict = field(default_factory=dict)
    cases_title: str = "Cases"
    rerun_key: str = ""
    route_samples: list = field(default_factory=list)

    def metric(self, label, value, scope):
        self.metrics.append(dict(label=label, value=value, scope=scope))

    def procedure(self, label, value):
        self.method.append(dict(label=label, value=value))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def human(key):
    return key.replace("_", " ").capitalize()


def case(name, group, expected, predicted, correct, **details):
    return dict(name=name, group=group, expected=expected, predicted=predicted,
                correct=correct, details=details)


def case_status(row):
    if row.get("outcome"):
        return row["outcome"]
    if type(row.get("correct")) is not bool:
        return "Recorded"
    expected, predicted = row.get("expected"), row.get("predicted")
    if predicted in (None, [], ""):
        return "Correct abstention" if row["correct"] else "Abstained"
    if row["correct"]:
        return "Correct"
    if isinstance(expected, list) and isinstance(predicted, list) and set(expected) & set(predicted):
        return "Partial"
    return "Incorrect"


def manifest(path):
    data = read(path)
    if data.get("schema") != SCHEMA:
        raise ValueError("Unrecognized desktop study schema")
    study = Study(path.parent, data["title"], data["description"])
    for key, required in (("metrics", ("label", "value", "scope")),
                          ("cases", ("name", "group", "expected", "predicted", "correct")),
                          ("method", ("label", "value"))):
        rows = data[key]
        if not isinstance(rows, list) or any(not isinstance(row, dict) or
                any(name not in row for name in required) for row in rows):
            raise ValueError(f"Invalid study field: {key}")
        setattr(study, key, rows)
    study.iteration = data.get("iteration", "unassigned")
    study.overview = data.get("overview", {})
    if not isinstance(study.iteration, str) or not isinstance(study.overview, dict) or not all(
            isinstance(v, str) for v in study.overview.values()):
        raise ValueError("Invalid study overview or architecture")
    study.arm_names = tuple(data.get("arm_names", ("Direct Inkling", "ANPM pipeline")))
    if len(study.arm_names) != 2 or not all(isinstance(v, str) for v in study.arm_names):
        raise ValueError("Two named comparison arms are required")
    study.pairs = data.get("pairs", [])
    if not isinstance(study.pairs, list) or any(not isinstance(row, dict) or
            any(k not in row for k in ("name", "id", "baseline", "candidate")) or
            any(not isinstance(row[k], dict) for k in ("baseline", "candidate")) for row in study.pairs):
        raise ValueError("Invalid timing pairs")
    for pair in study.pairs:
        for arm in (pair["baseline"], pair["candidate"]):
            if arm.get("elapsed_ms") is not None and not isinstance(arm["elapsed_ms"], (int, float)):
                raise ValueError("Invalid elapsed time")
    study.rerun_key = data.get("rerun_key", "")
    study.sources = list(data["sources"])
    if data.get("receipt_comparison") == "receipt-comparison.json":
        from moc_receipt_view import load_comparison
        load_comparison(study)
    if not study.pairs:
        study.pairs = recover_percentage_pairs(study)
    study.route_samples.extend(pair_observations(study))
    load_archived_routes(study)
    return study


def load_archived_routes(study):
    """Attach separately recorded teaching and profiling phases to their published study."""
    folder = study.folder
    if folder.name == "2026-12-07-percentage" and (folder / "measurements.json").is_file():
        study.route_samples.extend(primers(read(folder / "measurements.json")["primers"], condensed=False))
    if folder.name not in ("2026-12-07-ram-inference", "2026-12-07-pathway-latency"):
        return
    runtime_file = folder.parent / "2026-12-07-ram-pathways/runtime.json"
    if not runtime_file.is_file():
        return
    runtime = read(runtime_file)
    study.route_samples.extend(primers(runtime["primers"], condensed=True))
    if folder.name != "2026-12-07-pathway-latency":
        return
    for row in runtime["cases"]:
        direct, hybrid = row["direct"], row["hybrid"]
        study.route_samples.extend((
            observation("Published ordinary", NAMES["inkling_only"], "Full ordinary request",
                        row["id"],row["prompt"],direct["elapsed_ms"]),
            observation("Published hybrid", trace_label(hybrid), "Full request",
                        row["id"],row["prompt"],hybrid["elapsed_ms"],direct["elapsed_ms"],"Full ordinary request")))
    prompts = {r["id"]:r["prompt"] for r in runtime["cases"]}
    for row in read(folder / "profile.json")["samples"]["hits"]:
        mode = "History on" if row["history"] else "History off"
        study.route_samples.append(observation(mode, NAMES["anpm_only"], "Warm hit, full request",
                                    f"{row['id']} · round {row['cycle']+1}",prompts[row["id"]],row["wall_us"]/1000))


def router_archive(folder):
    r = read(folder / "router-mixed.json")
    primary = read(folder / "router-study.json")
    study = Study(folder, "Context router · pilot",
                  "A six-facet classifier trained on single tasks, then on synthetic combinations.")
    for title, report, key in (("Fresh compounds", r["fresh"]["mixed_metrics"], "compound"),
                               ("Fresh prompts", r["fresh"]["mixed_metrics"], "all"),
                               ("Reused split", r["results"], "all"),
                               ("Initial model", primary["results"], "all")):
        group = report[key]
        study.metric(title, f"{group['exact']} / {group['rows']}", "Exact facet sets")
    study.metric("Training rows", r["train_n"], f"{r['additional_lessons']} synthetic lessons added")
    study.metric("Router artifact", f"{r['model_bytes']:,} B", "Serialized mixed router")
    study.metric("Inference median", f"{r['warm_latency_median_us']:.2f} µs",
                 f"Router only · {r['warm_timing_n']} warm predictions")
    for group, rows in (("Fresh compounds", [v for v in r["fresh"]["rows"] if len(v["labels"]) > 1]),
                        ("Other fresh", [v for v in r["fresh"]["rows"] if len(v["labels"]) <= 1]),
                        ("Reused split", r["rows"])):
        for row in rows:
            study.cases.append(case(row["id"], group, row["labels"], row["predicted"], row["exact"],
                                    prompt=row["prompt"], family=row["family"], scores=row["scores"]))
    study.procedure("Supervision", r["label_source"])
    study.procedure("Training", r["mixed_protocol"])
    for key in ("algorithm", "features", "primary", "baseline", "threshold"):
        study.procedure(human(key), r["protocol"][key])
    study.procedure("Serving scope", "Facet scores are observational. The executable pathway has a separate admission check.")
    study.sources = ["README.md", "router-training.md", "router-mixed.json", "router-study.json",
                     "text-checks.json", "vision-checks.json", "desktop-complex.json"]
    return study


def article_archive(folder):
    text = read(folder / "text-tools-code/native.json")
    check = read(folder / "text-checks.json")
    vision = read(folder / "vision-checks.json")
    transfer = read(folder / "temperature-transfer/native.json")
    study = Study(folder, "Inkling article · local trials",
                  "Text, tool use, image description and code delivery with the local Inkling checkpoint.")
    rows = {r["case"]: r for r in text["requests"] + transfer["requests"]}
    groups = [("Sky explanation", "Text", "sky", ["sky"]),
              ("17 × 24", "Text", "multiply", ["multiply"]),
              ("Paris temperature", "Tool use", "paris_fixture", ["weather-call", "weather-answer"]),
              ("Changed temperature", "Tool use", "changed_input_multi_step", ["transfer-call", "transfer-answer"]),
              ("Plant Therapy", "Single-turn code", "plant", ["plant"]),
              ("Mountain shader", "Single-turn code", "shader", ["shader"])]
    for title, group, rubric, keys in groups:
        checks = check["checks"][rubric]
        calls = [rows[k] for k in keys]
        elapsed = sum(r["elapsed_ms"] for r in calls)
        passed = [k for k, v in checks.items() if v]
        study.metric(title, f"{elapsed / 1000:.2f} s", f"{len(calls)} native request(s) · {len(passed)}/{len(checks)} checks")
        row = case(title, group, list(checks), passed, all(checks.values()),
                   checks=checks, answer=calls[-1]["visible"], timings_ms=[r["elapsed_ms"] for r in calls],
                   stop_reasons=[r["finish_reason"] for r in calls])
        row["outcome"] = "Passed checks" if all(checks.values()) else "Failed checks"
        study.cases.append(row)
    counts = vision["counts"]
    study.metric("Sketch description", f"{counts['pass']} / {counts['total']}",
                 f"Graded fields · {counts['omitted']} omissions · {counts['contradiction']} contradictions")
    for field in vision["field_results"]:
        row = case(field["field"], "Sketch description", field["expected"], field["caption_evidence"],
                   field["status"] == "pass")
        row["outcome"] = human(field["status"])
        if row["predicted"] is None:
            row["predicted"] = "Omitted in caption"
        study.cases.append(row)
    for trial in read(folder / "vision/results.json")["trials"]:
        if trial["trial"] == "describe":
            continue
        row = case(trial["trial"], "Image to code", "HTML document", f"{trial['response_chars']} visible characters",
                   None, budget=trial["requested_tokens"], finish=trial["stop"], wall_ms=trial["wall_ms"])
        row["outcome"] = "No visible output" if not trial["response_chars"] else "Recorded"
        study.cases.append(row)
    browser = read(folder / "code-browser/browser.json")
    plant = browser["cases"]["plant"]
    study.cases.append(case("Plant Therapy follow-up", "Browser interaction", "Validation and matching actions",
                            plant["no_input_feedback"], None, matches=plant["matches"],
                            page_errors=plant["errors"], blocked_subrequests=plant["blocked_subrequests"]))
    for title, value in (("Text trials", text["method"]), ("Fixture transfer", transfer["method"]),
                         ("Text checks", check["method"]), ("Sketch checks", vision["method"]),
                         ("Browser follow-up", browser["scope"])):
        study.procedure(title, value)
    study.procedure("Environment", {k:text[k] for k in ("runtime", "model", "context", "seed", "temperature", "build")})
    study.sources = ["README.md", "text-checks.json", "text-tools-code/native.json", "temperature-transfer/native.json",
                     "vision-checks.json", "vision/results.json", "code-delivery/native.json",
                     "code-continuation/native.json", "code-browser/browser.json"]
    return study


def admission_archive(folder):
    data = read(folder / "desktop-live-pair.json")
    study = Study(folder, "Teacher-first pathway admission",
                  "Two consecutive desktop requests with an initially empty admission store.")
    for i, sample in enumerate(data["samples"]):
        run = sample["run"]
        title = "First request" if i == 0 else "Second request"
        route = trace_label(run)
        study.route_samples.append(observation(title, route, "Internal request timer", title, run["prompt"], run["elapsed_ms"]))
        study.metric(title, f"{run['elapsed_ms']:,.3f} ms", f"{route} · internal request timer")
        study.metric(f"{title} positions", run["prompt_rows"] + run["decode_rows"],
                     f"{run['prompt_rows']} prefill + {run['decode_rows']} decode")
        study.cases.append(case(title, route, sample["expected"], sample["displayed"],
                                sample["displayed"] == sample["expected"], prompt=run["prompt"],
                                admission=run["admission"], program=run["program"],
                                elapsed_ms=run["elapsed_ms"]))
    study.procedure("Protocol", data["method"])
    study.procedure("Admission", "The first request acquires a procedure after teacher and oracle checks. "
                    "The next eligible request binds fresh inputs to that procedure.")
    study.procedure("Interpretation", "One matched pair. No latency distribution or arithmetic counters were measured.")
    study.sources = ["README.md", "desktop-live-pair.json", "native-observer.json"]
    return study


def frozen_archive(folder):
    data = read(folder / "frozen-graph.json")
    paired, bank = data["paired_summary"], data["manifest"]
    study = Study(folder, "Frozen composition and controls",
                  "A held-out calendar program, known programs and required abstentions under a frozen graph.")
    prompts = {case["id"]: case["methods"]["compose"]["run"]["stages"][0]["details"]["source"]
               for case in data["cases"]}
    for row in data["native_pairs"]:
        scope = "Full ordinary request"
        study.route_samples.extend((
            observation("Ordinary",NAMES["inkling_only"],scope,row["id"],prompts[row["id"]],row["control_wall_ms"]),
            observation("Frozen composition",NAMES["anpm_only"] if row["graph_route"] else NAMES["fallback"],
                        "Full request",row["id"],prompts[row["id"]],row["hybrid_wall_ms"],row["control_wall_ms"],scope)))
    for title, scope in (("Held-out composition", "heldout"), ("Known composition", "known")):
        row = data["summary"]["compose"][scope]
        study.metric(title, f"{row['graph_correct']} / {row['n']}", "Answers produced by composition")
    study.metric("Inkling positions avoided", f"{paired['inkling_row_avoidance']:.2%}",
                 f"{paired['ordinary_all_rows']:,} ordinary → {paired['hybrid_inkling_all_rows']:,} hybrid")
    study.metric("Neural-operation NCAR", paired["neural_op_ncar"], paired["ncar_note"])
    for key, title in (("ordinary_full_wall", "Ordinary latency"), ("hybrid_full_wall", "Hybrid latency")):
        study.metric(title, f"{paired[key]['median_ms']:,.2f} ms",
                     f"Median · {paired['n']} matched requests")
    study.metric("Native fallbacks", f"{paired['n_fallback']} / {paired['n']}", "Matched hybrid requests")
    for key, title in (("graph_bytes", "Graph"), ("router_bytes", "Router"), ("artifact_bytes", "Complete artifact")):
        study.metric(title, f"{bank[key]:,} B", "Serialized bytes in the frozen bank")
    if (folder / "graph-memory.json").is_file():
        rss = read(folder / "graph-memory.json")["process_kib"]
        for key in ("before_fit", "after_fit", "after_256_queries"):
            study.metric(f"RSS {key.replace('_', ' ')}", f"{rss[key]['VmRSS']:,} KiB",
                         "Whole-process resident memory in separate run")
    for record in data["cases"]:
        observed = record["methods"]["compose"]
        run = observed["run"]
        study.cases.append(case(record["id"], record["split"], record["oracle"], run.get("answer") or None,
                                observed["grade"]["route_and_answer_correct"],
                                prompt=run["stages"][0]["details"].get("source"),
                                reason=run.get("reason"), program=run.get("program"),
                                controls={key: item["grade"] for key, item in record["methods"].items()}))
    for key, value in data["method"].items():
        study.procedure(human(key), value)
    study.procedure("Environment", data["environment"])
    study.sources = ["README.md", "environment.txt", "frozen-graph.json", "encoder.json", "ordinary.json",
                     "bank-growth.json", "graph-memory.json", "transformer-reference.json"]
    return study


def replay_archive(folder):
    data = read(folder / "paired-01.json")
    summary = data["summary"]
    study = Study(folder, "Historical exact-replay control",
                  "The retired exact-token experiment measured here predates the composition runtime.")
    for key, title in (("warm_ordinary", "Native inference"), ("warm_hit", "Exact replay")):
        row = summary[key]
        study.metric(title, f"{row['median_ms']:,.3f} ms", f"Median · {row['n']} warm requests")
    for key, title in (("graph_before_pair", "Initial graph"), ("graph_after_pair", "Recorded graph")):
        row = summary[key]
        study.metric(title, f"{row['file_bytes']:,} B", f"Disk · {row['nodes']} nodes · {row['edges']} edges")
    study.procedure("Protocol", data["method"])
    study.procedure("Environment", {k:data["environment"][k] for k in ("distro","kernel","cpu","gpu_and_driver")})
    study.sources = ["README.md", "paired-01.json", "paired-01-provenance.json", "upstream-cache-profiles.json"]
    return study


def native_archive(path):
    data = read(path)
    study = Study(path.parent, "Inkling native throughput", "llama-bench on the local 8GB GGUF and RTX 4070.")
    for row in data["results"]:
        name = "Prompt processing" if row["n_prompt"] else "Token generation"
        study.metric(name, f"{row['avg_ts']:.2f} tok/s",
                     f"{row['n_prompt'] or row['n_gen']} positions · {len(row['samples_ts'])} trials")
    study.metric("Peak process RSS", f"{data['peak_native_process_rss_kib']:,} KiB", "Native process")
    study.procedure("Command", data["command"])
    study.procedure("Kernel", data["kernel"])
    study.procedure("Model SHA-256", data["model_sha256"])
    study.sources = [path.name]
    return study


def packed_index_archive(folder):
    data = read(folder / "results.json")
    if data["schema"] != "anpm.packed-index-study.v1":
        raise ValueError("Unknown packed index study format")
    count = data["count"]
    rows = data["rows"]
    study = Study(folder, "Packed pathway index lookup",
                  f"What does it cost to find and decode one of the same {count} saved pathways?")
    study.iteration = "packed-index"
    study.arm_names = ("Growing Python index", "Packed C++ snapshot")
    study.overview = dict(
        purpose=study.description,
        architecture="The growing store admits and checkpoints pathways. The C++ experiment freezes a committed generation and looks up graphs by their full contract IDs.",
        baseline="The current Python index with its lock and eviction bookkeeping.",
        candidate="A sorted directory and contiguous graph bytes in one native allocation, accessed from Python.",
        method="Both arms receive the same contract and return the same decoded program. The timer includes hashing and decoding. A frozen Python dictionary provides a read-only control.",
        result=(f"The growing Python index used {rows['python']['ram_bytes']:,} B and the packed C++ snapshot "
                f"used {rows['cpp']['ram_bytes']:,} B. Memory → Index benchmark shows both lookup distributions."),
        limits="These are warm index lookups over a fixed set. Training, graph execution and Inkling inference are outside the timer.",
    )
    for key, title in zip(("python", "cpp"), study.arm_names):
        row = rows[key]
        study.metric(title + " · index RAM", f"{row['ram_bytes']:,} B", f"{count} pathways")
        study.metric(title + " · median lookup", f"{row['lookup_p50_ns'] / 1000:.3f} µs", "Contract to decoded program")
        study.metric(title + " · p95 lookup", f"{row['lookup_p95_ns'] / 1000:.3f} µs", "Contract to decoded program")
    study.procedure("Timing protocol", study.overview["method"])
    study.sources = ["README.md", "protocol.md", "results.json"]
    return study


def warm_control_archive(folder):
    report = read(folder / "benchmark.json")
    summary = report["summary"]
    study = Study(folder, "Second-bypass control and ANPM",
                  "Median request times for the 200-litre question. The first bypass warms Inkling and is excluded from every control median.")
    study.iteration = "ram-pathways"
    study.arm_names = ("Warmed Inkling", "ANPM enabled")
    roles = (("bypass_second", "Inkling only · second bypass"),
             ("learn", "Inkling answers · ANPM learns"),
             ("hit", "ANPM only · same prompt"),
             ("changed_hit", "ANPM only · changed prompt"))
    measured = [(title, summary[key], "off") for key, title in roles]
    pairs_path = folder / "prefix-pairs.json"
    if pairs_path.is_file():
        pairs = read(pairs_path)["summary"]
        measured.extend((title + " · prefix cache on", pairs[key], "on")
                        for key, title in roles[:2])
    for title, row, cache_mode in measured:
        elapsed = row["wall_ms_median"]
        prompt, decode = row["prompt_rows"], row["decode_rows"]
        cached = row["cached_prompt_positions"]
        workload = (f"{prompt} prompt + {decode} decode positions, {cached} cached prompt positions (cache {cache_mode})"
                    if cached is not None else f"{prompt} prompt + {decode} decode positions")
        study.metric(title, f"{elapsed:,.3f} ms", f"Median of {row['n']} calls · {workload}")
    study.overview = dict(
        purpose=study.description,
        architecture=DESIGNS["ram-pathways"],
        baseline="Two consecutive bypass calls use the same prompt and model settings. Only the second call enters the control median.",
        candidate="An isolated empty ANPM sends the same prompt to Inkling and validates its equation. Subsequent hits execute the admitted graph.",
        method="The first four rows use the ordinary runtime with prompt caching disabled. The model reports the number of reused prompt positions. The separately labelled prefix-cache rows, when present, have their own warmed control.",
        result="The measurement table separates teacher inference plus admission from graph execution. The fourth row changes the wording and inputs.",
        limits="The timed calls exclude UI painting. The two-call cache diagnostic is outside the reported medians.",
    )
    study.procedure("Matched prompt", report["prompts"]["matched"])
    study.procedure("Changed prompt", report["prompts"]["changed"])
    study.procedure("Control warm-up", study.overview["baseline"])
    study.procedure("Measurement", study.overview["method"])
    for title, row, _ in measured:
        study.procedure(title + " · observed range",
                        f"{row['wall_ms_min']:,.3f}–{row['wall_ms_max']:,.3f} ms over {row['n']} calls")
    probe = report.get("prefix_reuse_probe", {}).get("calls", [])
    if probe:
        counts = ", ".join(str(row["cached_prompt_positions"]) for row in probe)
        study.procedure("Separate cache-enabled probe", f"The successive calls reused {counts} prompt positions respectively. These calls are outside the timing table.")
    if pairs_path.is_file():
        study.procedure("Prefix-cache pairs", "An excluded, identical bypass request primes the cache immediately before each measured teacher call. Bypass and learning run in balanced order across pairs. Compare the two cache-on rows with each other.")
    mixed_path = folder / "mixed-live.json"
    if mixed_path.is_file():
        mixed = read(mixed_path)
        for key, name, expected in (
            ("known", "Run the admitted clause alone", "ANPM"),
            ("partial", "Pair that clause with an unlearned one", "Inkling"),
            ("teach_missing_alone", "Teach the missing clause alone", "Inkling"),
            ("combined", "Repeat the combined request", "ANPM"),
        ):
            observed = mixed[key]
            who = {"moc": "ANPM", "inkling": "Inkling"}.get(observed["route"], observed["route"])
            details = dict(prompt=observed["prompt"], answer=observed["answer"],
                           serving_decision=observed["decision"],
                           saved_pathways=f"{len(observed['checkpoints_before'])} → {len(observed['checkpoints_after'])}",
                           model_positions=f"{observed['prompt_rows']} prompt + {observed['decode_rows']} decode")
            if observed["reason"]:
                details["reason"] = observed["reason"]
            if key in ("partial", "combined"):
                details["compound_node_events"] = len(observed["compound_node_events"])
                submitted = [call["submitted"] for call in observed["model_calls"]]
                if submitted == [observed["prompt"]]:
                    details["teacher_received"] = "Full original compound request"
                else:
                    details["teacher_received"] = "\n".join(submitted) or "No teacher call"
            row = case(name, "Mixed request · same growing store", expected, who, expected == who, **details)
            row["title"] = name
            row["outcome"] = f"{who} · {observed['decision']}"
            if key == "partial":
                row["route_explanation"] = (observed["reason"] + ". "
                    + details["teacher_received"] + f". {details['compound_node_events']} compound node events.")
            elif key == "known":
                row["route_explanation"] = "The remaining-volume graph was already admitted and supplied the answer."
            elif key == "teach_missing_alone":
                row["route_explanation"] = "The single-question handler asked Inkling, verified the equation and admitted the missing graph."
            else:
                row["route_explanation"] = observed["reason"]
            study.cases.append(row)
    study.sources = [name for name in ("README.md", "benchmark.json", "prefix-pairs.json", "warm_bypass.py", "prefix_pairs.py", "routes.json", "mixed-live.json")
                     if (folder/name).is_file()]
    return study


def subtask_archive(folder):
    report = read(folder / "results.json")
    if report.get("schema") != 1:
        raise ValueError("Unsupported subtask study format")
    study = Study(folder, "Independent clauses and learned clarifications",
                  "Inspect which part ANPM answered, what Inkling received, and what the next request could reuse.")
    study.iteration = "subtask-learning"
    study.arm_names = ("Inkling alone", "ANPM enabled")
    study.overview = dict(
        purpose=study.description,
        architecture=DESIGNS[study.iteration],
        baseline="The measured second Inkling bypass answers the complete two-clause prompt. The preceding identical primer is excluded.",
        candidate="Answer each independently bound clause with its applicable engine. Validate teacher lessons before reuse.",
        method="Read the requests in recorded order. Compare engine inputs, outputs and saved graph counts across encounters.",
        limits="Request times are observations for the recorded prompts. Different input conditions can require different work.",
    )
    control = report.get("baseline", {}).get("scored_bypass")
    if control:
        study.metric("Inkling only · scored second bypass", f"{control['wall_ms']:,.3f} ms",
                     f"Full two-clause prompt · {control['prompt_rows']} prompt + {control['decode_rows']} decode")
        study.procedure("Inkling-only control", control["prompt"])
    if report.get("methodology"):
        study.procedure("Isolation and timer", report["methodology"])
    for row in report["cases"]:
        calls = row["teacher_calls"]
        before, after = len(row["checkpoints_before"]), len(row["checkpoints_after"])
        positions = f"{row['prompt_rows']} prompt + {row['decode_rows']} decode"
        details = dict(prompt=row["prompt"], answer=row["answer"], serving_decision=row.get("decision"),
                       teacher_received="\n\n".join(c["submitted"] for c in calls) or "No teacher call",
                       model_positions=positions, saved_pathways=f"{before} → {after}",
                       request_time=f"{row['wall_ms']:,.3f} ms")
        if row.get("image"):
            details["image"] = row["image"]
        if row.get("ordinary_teacher"):
            details["ordinary_inkling_answer"] = row["ordinary_teacher"]["answer"]
            details["same_words_as_ordinary_inkling"] = "Yes" if row.get("verbatim_match") else "No"
        if row.get("negative_lesson"):
            lesson = row["negative_lesson"]
            details["clarification_condition"] = human(lesson["reason"])
        if "resident_bytes_after" in row:
            details["resident_pathway_memory"] = f"{row['resident_bytes_before']:,} → {row['resident_bytes_after']:,} B"
        checks = row.get("checks", {})
        if checks:
            details["checks"] = "\n".join(f"{human(k)} · {'pass' if v else 'fail'}" for k,v in checks.items())
        clause_routes = []
        for clause in row.get("subtasks", []):
            owner = {"anpm": "ANPM", "inkling": "Inkling"}.get(clause["answered_by"], clause["answered_by"])
            clause_routes.append(f"Clause {clause['question_number']} · {owner} ({clause['decision']})")
        if clause_routes:
            details["clause_routes"] = "\n".join(
                f"{caption}\n{clause['prompt']}" for caption, clause in zip(clause_routes, row["subtasks"]))
        if control and row["prompt"] == control["prompt"]:
            details["same_prompt_inkling_only"] = f"{control['wall_ms']:,.3f} ms · {control['prompt_rows']} prompt + {control['decode_rows']} decode"
        who = row["route"]
        if row.get("negative_lesson") and calls:
            who = "Inkling · clarification " + str(row["negative_lesson"]["decision"])
        observed = case(row["id"], row["group"], row.get("expected"), who, row.get("passed"), **details)
        observed["title"] = row["label"]
        observed["route_explanation"] = "   /   ".join(clause_routes) or row.get("reason") or who
        study.cases.append(observed)
        study.metric(row["label"], details["request_time"],
                     f"{who} · {len(calls)} teacher call{'s' if len(calls) != 1 else ''} · {positions} · graphs {before} → {after}")
    checks = [r["passed"] for r in report["cases"] if isinstance(r.get("passed"), bool)]
    if checks:
        study.overview["result"] = f"{sum(checks)} of {len(checks)} requests passed their recorded checks. Select a case to inspect the teacher input and answer."
    study.procedure("Timing", "Each row describes one recorded request. Teacher-bound and local measurements carry explicit position counts.")
    study.sources = [name for name in ("README.md", "results.json", "panel.json", "study.py", "control.json", "ordinary.json") if (folder/name).is_file()]
    return study


def planner_archive(folder):
    study = Study(folder, "Oven and retail conditional", "Trace the observed temperature, selected branch and subtotal.")
    load_planner(study, read(folder / "results.json"))
    return study


def sleep_archive(folder):
    study = Study(folder, "Selecting a consolidation layout", "Compare measured bytes and latency for proposed rewrites.")
    load_sleep(study, read(folder / "results.json"))
    return study


def direct_archive(folder):
    study = Study(folder, "Direct calls to shared calculations", "Compare routes, resident memory and native timings on the same learned pathways.")
    direct_view.load(study, read(folder / "results.json"))
    return study


def phrase_archive(folder):
    study = Study(folder, "Learning unfamiliar comparisons from fallback", "From Inkling’s first answer to a reusable conditional phrase.")
    load_phrases(study, read(folder / "results.json"))
    return study


def nomination_archive(folder):
    study = Study(folder, "Learning the next concept from Inkling", "Does teacher-supervised nomination improve unfamiliar conditional requests?")
    load_nomination(study, read(folder / "evaluation.json"))
    return study


def load_studies(root=DEFAULT_ARCHIVE):
    """A partial archive keeps its readable studies; errors are surfaced in the viewer."""
    studies, errors = [], []
    # A measured revision can live beside its acquisition evidence under a parent study.
    paths = [*root.glob("*/desktop-study.json"), *root.glob("*/*/desktop-study.json"),
             *root.glob("*/*/*/desktop-study.json")]
    discovered = [(path, manifest) for path in sorted(paths, reverse=True)]
    known = [(direct_view.REPORT, direct_archive), (PHRASE_REPORT, phrase_archive), (NOMINATION_REPORT, nomination_archive), (PLANNER_REPORT, planner_archive), (SLEEP_REPORT, sleep_archive),
             (SUBTASK_REPORT, subtask_archive),
             (WARM_CONTROL_REPORT, warm_control_archive),
             ("2026-12-12-packed-index/results.json", packed_index_archive),
             ("2026-12-07-inkling-article/router-mixed.json", router_archive),
             ("2026-12-07-inkling-article/text-checks.json", article_archive),
             ("2026-12-07-admission/desktop-live-pair.json", admission_archive),
             ("2026-12-07-moc/frozen-graph.json", frozen_archive),
             ("2026-12-06-native-path/paired-01.json", replay_archive),
             ("2026-12-05-inkling-native-bench.json", native_archive)]
    for name, loader in known:
        path = root / name
        if path.is_file():
            discovered.append((path if loader == native_archive else path.parent, loader))
    for path, loader in discovered:
        try:
            study = loader(path)
            if study.title in GUIDES and not study.overview:
                iteration, purpose, baseline, candidate, method, result, limits = GUIDES[study.title]
                study.iteration = iteration
                study.arm_names = (baseline[0], candidate[0])
                study.overview = dict(purpose=purpose, architecture=DESIGNS[iteration],
                                      baseline=baseline[1], candidate=candidate[1],
                                      method=method, result=result, limits=limits)
            studies.append(study)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"{path.name}: {exc}")
    return studies, errors
