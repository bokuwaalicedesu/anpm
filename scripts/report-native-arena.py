"""Render the numerical arena study from recorded request samples."""
from argparse import ArgumentParser
import json
from pathlib import Path

from moc_curriculum import write_durable

STUDY = Path(__file__).resolve().parents[1] / "docs/experiments/2026-12-07-native-arena"
TITLES = dict(producer_first="Compute the shared amount first", producer_last="Compute the shared amount last",
              changed_base="Change the starting amount", changed_rate="Change the percentage",
              changed_unit="Change litres to dollars", coincident_amount="Use different inputs with the same product")


def us(arm):
    return arm["median_ns"] / 1000


def total_ops(arm):
    return sum(c["operations"] for c in arm["calls"])


def summary(calls):
    return "\n".join(f"{c['operation'].replace('_',' ')} on {c['base']} {c['unit']} at {c['rate']}% = {c['answer']}"
                     for c in calls)


def side(arm):
    transfers = sum(len(c["transfers"]) for c in arm["calls"])
    return dict(route_kind="anpm_only",elapsed_ms=us(arm)/1000,positions=0,
                grade=f"Exact · {total_ops(arm)} arithmetic operations",
                reason=f"{transfers} observed transfers. All exact answers and visited node values verified.",
                answer=summary(arm["calls"]),timing_scope=f"Median of {arm['n']} warm compound requests")


def metric(label, value, scope):
    return dict(label=label, value=value, scope=scope)


def build(data):
    scenarios = data["scenarios"]
    primary = scenarios["producer_first"]
    p, c = primary["arms"]["python_linked"], primary["arms"]["native_linked"]
    core = primary["native_kernel"]
    desktop = data["desktop"]
    arena, plan_stats = data["arena"], primary["plan_stats"]
    overview = dict(
        purpose="Does resolving a durable dendrite into a prepared C++ plan make a repeated numerical request faster?",
        architecture="The same three admitted equations execute in the existing Python evaluator or a C++20 slab arena. The prepared plan maps link endpoints into stable native storage. A request supplies fresh typed values.",
        baseline="The Python request evaluates exact fractions. Its timer includes opening the request, checking the current graph connections and decoding the result trace.",
        candidate="The C++ request executes a previously prepared plan, then returns exact results and node values to Python. Separate native-loop measurements exclude Python binding conversion and trace decoding.",
        method=f"One pinned WSL CPU. {data['repeats']} observations per request and arm after warm-up. Four-arm order is balanced. Both arms execute on the CPU and use zero Inkling positions.",
        result=f"The connected donor-first request took {us(p):.2f} µs in Python and {us(c):.2f} µs through the C++ binding. Inside the native loop, the median moved from {core['independent']['median_ns']:.1f} to {core['linked']['median_ns']:.1f} ns when reuse removed four arithmetic operations.",
        limits="Preparing a plan and changing language happen together. These trials provide no isolated measure of cache locality. The guarded int64 rational domain, three tiny graphs and host load limit extrapolation.")
    metrics = [
        metric("Teacher inference", "0 positions in every arm", "CPU numerical request over the same previously admitted Inkling equations."),
        metric("Native-only independent / linked", f"{core['independent']['median_ns']:.1f} / {core['linked']['median_ns']:.1f} ns", "Median of 25 blocks, each containing 1,024 calls including native trace writes."),
        metric("Linked through Python / C++ binding", f"{us(p):.2f} / {us(c):.2f} µs", "Full three-calculation numerical request with Python-visible trace."),
        metric("Desktop Python / C++", f"{us(desktop['times']['python']):.2f} / {us(desktop['times']['native']):.2f} µs", "Two normal desktop questions from binding through text formatting and trace creation. GUI drawing excluded."),
        metric("Load library and create empty arena", f"{arena['create_and_load_library_ns']/1e6:.3f} ms", "One observation before timing warm requests."),
        metric("Add three graph records", f"{arena['add_three_graphs_ns']/1000:.1f} µs", "One observation on the initially empty arena, after discovering links in the Python store."),
        metric("Prepare independent / linked plans", " / ".join(f"{v/1000:.1f}" for v in primary["plan_times_ns"])+" µs",
               "One preparation per arm before donor-first warm requests, using the same populated arena."),
        metric("Three-graph arena", f"{arena['populated']['used_bytes']:,} used / {arena['populated']['reserved_bytes']:,} reserved B", "Native owned structures and capacity, including the initial slab."),
        metric("Independent / connected plans", f"{plan_stats[0]['reserved_bytes']} / {plan_stats[1]['reserved_bytes']} reserved B", "Each plan shares the same native arena. Python state, allocator overhead, request scratch and checkpoint bytes are outside these numbers.")]
    cases, pairs = [], []
    for key, row in scenarios.items():
        title = TITLES[key]
        for suffix, desc in (("independent","independent"),("linked","links enabled")):
            py, native = row["arms"]["python_"+suffix], row["arms"]["native_"+suffix]
            case_name = f"{title} · {desc}"
            pairs.append(dict(id=f"{key}_{suffix}",name=case_name,prompt=summary(py["calls"]),baseline=side(py),candidate=side(native)))
            cases.append(dict(name=case_name,group=desc,expected=summary(py["calls"]),predicted=summary(native["calls"]),
                              correct=py["calls"]==native["calls"],details=dict(prompt=case_name,checks=native["calls"])))
    cases.append(dict(name="Missing active reference",group="Guard",expected="Calculate without a cross-path transfer",
                      predicted="No transfers recorded after removing active references",
                      correct=not desktop["revocation"]["transfers_while_revoked"],details=desktop["revocation"]))
    cases.append(dict(name="Recovered active reference",group="Guard",expected="Restore the original checked transfer",
                      predicted="Original node IDs and value returned after rediscovery",
                      correct=bool(desktop["revocation"]["restored"]),details=desktop["revocation"]))
    def desktop_side(backend):
        r,t = desktop["results"][backend],desktop["times"][backend]
        return dict(route_kind="anpm_only",elapsed_ms=us(t)/1000,positions=0,grade="Exact",
                    reason=f"{r['operations']} arithmetic nodes and {len(r['transfers'])} verified transfers",
                    answer=r["answer"],timing_scope="Median full desktop evaluation, binding to formatted trace")
    pairs.append(dict(id="desktop",name="Two questions through the desktop evaluator",prompt=desktop["prompt"],
                      baseline=desktop_side("python"),candidate=desktop_side("native")))
    return dict(schema="anpm.desktop-study.v1",title="How much does a prepared C++ dendrite cost?",iteration="native-arena",
                description=overview["purpose"],overview=overview,arm_names=["Python reference","C++ arena"],
                metrics=metrics,cases=cases,pairs=pairs,method=[dict(label=k.capitalize(),value=v) for k,v in overview.items()],
                sources=["README.md","protocol.md","timings.json"])


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("study",nargs="?",type=Path,default=STUDY)
    path=parser.parse_args().study
    write_durable(path/"desktop-study.json",build(json.loads((path/"timings.json").read_bytes())))
