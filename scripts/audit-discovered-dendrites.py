"""Evaluate the discovery learner against independently sealed graph sites and exact arithmetic."""
from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
import operator
from pathlib import Path
from tempfile import TemporaryDirectory

from moc_context_links import contract_id
from moc_curriculum import write_durable
from moc_ram import RamAdmissions


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-dendrite-discovery"
PANEL = ROOT / "benchmarks/dendrite-discovery/heldout-v1.json"
SEAL = "bfa863696a1477dbaed1c0399bade4c8f15b046c9fe51a9ef6d80736a5e70ffb"
FUNCTIONS = {"add":operator.add,"subtract":operator.sub,"multiply":operator.mul,"divide":operator.truediv}
TERMS = {"base":(1,0,0), "rate":(0,1,0), "fee":(0,0,1)}
CONSTANT = (0,0,0)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load_sources():
    if digest(PANEL) != SEAL:
        raise ValueError("The independent discovery panel changed")
    fixture = json.loads(PANEL.read_bytes())
    for name, expected in fixture["source_files"].items():
        if digest(ROOT/name) != expected:
            raise ValueError("An original graph source changed")
    published = ROOT/"docs/experiments/2026-12-07-ram-pathways/learned-graph.json"
    money = ROOT/"docs/experiments/2026-12-07-learned-order/teaching-graphs"
    records = {r["contract"]["operation"]:r for r in [*json.loads(published.read_bytes())["rows"], *RamAdmissions(money).records()]}
    for name, r in records.items():
        sealed = fixture["sources"][name]
        if (r["contract"] != sealed["contract"] or r["graph"] != sealed["graph"] or
                r["provenance"]["teacher_request_id"] != sealed["teacher_id"] or
                r["provenance"]["teacher_answer_sha256"] != sealed["teacher_answer_sha256"]):
            raise ValueError("Teacher evidence or graph differs from the sealed record")
    return fixture, records


def poly(op, left, right):
    if op in {"add","subtract"}:
        result = {k:FUNCTIONS[op](left.get(k,0),right.get(k,0)) for k in left.keys()|right.keys()}
    elif op == "multiply":
        result = defaultdict(Fraction)
        for a,x in left.items():
            for b,y in right.items():
                result[tuple(i+j for i,j in zip(a,b,strict=True))] += x*y
    elif op == "divide" and set(right) == {CONSTANT} and right[CONSTANT]:
        result = {k:v/right[CONSTANT] for k,v in left.items()}
    else:
        raise ValueError("Outside the polynomial proof domain")
    return {k:v for k,v in result.items() if v}


def describe(record):
    """Ordered trees name semantic input roles. Sparse polynomials certify their exact values."""
    expressions, polys = [], []
    for node in record["graph"]["nodes"]:
        op = node["op"]
        if op == "constant":
            literal = Fraction(node["value"])
            expr, p = ("constant",str(literal)), {CONSTANT:literal}
        elif op in ("base","parameter","rate"):
            role = op
            if op == "parameter":
                role = {"discount":"rate","flat_fee":"fee"}[record["contract"]["operation"]]
            expr, p = (role,), {TERMS[role]:Fraction(1)}
        else:
            l,r = node["inputs"]
            expr, p = (op,expressions[l],expressions[r]), poly(op,polys[l],polys[r])
        expressions.append(expr)
        polys.append(p)
    return expressions, polys


def val(nodes, index, *, base, rate):
    vals = []
    for n in nodes[:index+1]:
        op = n["op"]
        if op in FUNCTIONS:
            a,b = n["inputs"]
            result = FUNCTIONS[op](vals[a],vals[b])
        else:
            result = Fraction(n["value"] if op=="constant" else base if op=="base" else rate)
        vals.append(result)
    return vals[index]


def oracle():
    fixture, records = load_sources()
    rows = []
    for c in fixture["cases"]:
        if not c["expected_maximal_sites"]:
            continue
        left,right = (records[name] for name in c["records"])
        (lt, lp), (rt, rp) = describe(left), describe(right)
        for site in c["expected_maximal_sites"]:
            i, j, meaning = site["left"],site["right"],site["meaning"]
            variables = (1,1,0) if meaning=="percentage_amount" else (0,1,0)
            expected_poly = {variables:Fraction(1,100)}
            if lt[i]!=rt[j] or lp[i]!=rp[j] or lp[i]!=expected_poly:
                raise ValueError(f"Ordered roles or symbolic coefficients disagree for {c['id']}")
            answers = []
            for change in c["challenge_values"]:
                values = [val(record["graph"]["nodes"], site_idx, base=change["base"],rate=change["rate"])
                          for site_idx,record in ((i,left),(j,right))]
                if values != [Fraction(change[meaning])]*2:
                    raise ValueError("Independently frozen site value differs")
                answers.append(str(values[0]))
            rows.append(dict(id=c["id"], tree=lt[i], polynomial=f"{variables} times 1/100", changed_values=answers))
    challenges = []
    for x in fixture["counterexamples"]:
        given, changed = [], []
        for base, rate, answers in [(x["base"],x["rate"],given),(x["changed_base"],x["changed_rate"],changed)]:
            for name in x["pair"]:
                if name in records:
                    g = records[name]["graph"]
                    number = val(g["nodes"],g["output"],base=base,rate=rate)
                elif name=="reversed-subtraction":
                    g = deepcopy(records["discount"]["graph"])
                    g["nodes"][g["output"]]["inputs"].reverse()
                    number = val(g["nodes"],g["output"],base=base,rate=rate)
                else:
                    number = Fraction(100)/Fraction(rate) if name=="reciprocal" else Fraction(rate)/100
                answers.append(str(number))
        if given!=x["observed"] or changed!=x["changed"] or given[0]!=given[1] or changed[0]==changed[1]:
            raise ValueError("Counterexample disagrees with the independent evaluator")
        challenges.append(dict(id=x["id"],first_results=given,changed_results=changed))
    return dict(panel_sha256=SEAL, sites=rows, coincident_outputs=challenges)


def sample(records, case):
    selected = {key:deepcopy(records[key]) for key in case["records"]}
    mutation=case.get("mutation")
    if mutation:
        r = selected[mutation["subject"]]
        action = mutation["action"]
        if action == "drop_provenance":
            r["provenance"] = {}
        elif action == "swap_operands":
            r["graph"]["nodes"][mutation["node"]]["inputs"].reverse()
        elif action == "replace_domain":
            r["contract"]["domain"] = mutation["domain"]
    return selected


def seed(folder, selected):
    store=RamAdmissions(folder)
    for r in selected.values():
        store.admit(r["contract"], [n["op"] for n in r["graph"]["nodes"]], r["provenance"], graph=r["graph"])
    return store


def endpoints(raw, selected):
    names={contract_id(r["contract"]):n for n,r in selected.items()}
    return frozenset(((names[raw["source_id"]],raw["source_node"]),
                      (names[raw["target_id"]],raw["target_node"])))


def link_checks(rows, selected, case):
    observed = [endpoints(link, selected) for link in rows]
    formal = []
    for sites in observed:
        if len(sites) != 2:
            return False, "A dendrite links a site to itself", []
        (name1,i),(name2,j) = sorted(sites)
        left, right = selected[name1], selected[name2]
        lt, lp = describe(left)
        rt, rp = describe(right)
        structural, symbolic = lt[i]==rt[j], lp[i]==rp[j]
        agrees = []
        for c in case.get("challenge_values", []):
            agrees.append(val(left["graph"]["nodes"],i,base=c["base"],rate=c["rate"]) ==
                          val(right["graph"]["nodes"],j,base=c["base"],rate=c["rate"]))
        formal.append(dict(sites=sorted(sites),ordered_role_tree_equal=structural,
                           polynomials_equal=symbolic,changed_inputs_equal=agrees))
    a,b = case["records"]
    expected = [frozenset(((a,r["left"]),(b,r["right"]))) for r in case["expected_maximal_sites"]]
    exact = set(observed)==set(expected) and len(observed)==len(expected)
    proofs = all(check["ordered_role_tree_equal"] and check["polynomials_equal"] and all(check["changed_inputs_equal"]) for check in formal)
    return exact and proofs, "Exact maximal sites and independent checks passed." if exact and proofs else "Expected and observed sites or proofs differ.", formal


def group_grade(raw, selected, case):
    pairs = [endpoints(r,selected) for r in raw]
    # A single representative yields exactly an undirected spanning tree per projected site.
    def spanning(sites):
        edges = [e for e in pairs if e<=sites]
        reached={next(iter(sites))}
        for _ in range(len(sites)):
            for e in edges:
                if e & reached:
                    reached |= e
        return reached==sites and len(edges)==len(sites)-1
    amounts = {(n,4) for n in ("amount_lost","increased_final","discount")}
    ok = spanning(amounts)
    if case["id"]=="M01":
        ok &= len(pairs)==2
    else:
        fractions = {("remaining",4),("amount_lost",3),("increased_final",3),("discount",3)}
        # Those who already share the larger expression need no second, nested edge.
        usable = [p for p in pairs if ("remaining",4) in p and p<=fractions]
        ok &= len(usable)==1 and len(pairs)==3
    return bool(ok)


def runtime_checks(records, folder):
    from moc_dendrite_numeric import discover_numeric
    from moc_dendrite_numeric import NumericalRequest

    names = ("amount_lost","increased_final","discount")
    selected = {n:records[n] for n in names}
    store = seed(folder,selected)
    report = discover_numeric(store)
    results = []
    request = NumericalRequest(store)
    series = (("amount_lost","87","12.5","dollars"),
              ("discount","87","12.5","dollars"),
              ("increased_final","87","12.5","dollars"),
              ("discount","64","25","dollars"),
              ("amount_lost","87","12.5","litres"),
              ("increased_final","87","12.5","litres"))
    for name,base,rate,unit in series:
        record=selected[name]
        binding=dict(base=base,rate=rate,parameter=rate,unit=unit)
        out = request.evaluate(record["contract"],binding)
        truth = val(record["graph"]["nodes"],record["graph"]["output"],base=base,rate=rate)
        isolated_ops=sum(n["op"] in FUNCTIONS for n in record["graph"]["nodes"])
        results.append(dict(operation=name,base=base,rate=rate,unit=unit,expected=str(truth),
                            actual=str(out["value"]),correct=out["value"]==truth,
                            baseline_arithmetic_nodes=isolated_ops, executed_arithmetic_nodes=out["operations"],
                            reused=out["reused"]))
    # No prior concrete result can be present in a completely new request.
    restart = NumericalRequest(RamAdmissions(folder)).evaluate(selected["discount"]["contract"],
            dict(base="87",rate="12.5",parameter="12.5",unit="dollars"))
    no_cross_request=not restart["reused"]
    return dict(rows=results,replicated_links=len(report["registered"]),new_request_reuse=restart["reused"],
                fresh_request_started_without_values=no_cross_request)


def evaluate(study):
    from moc_dendrite_numeric import discover_numeric

    panel,records = load_sources()
    rows, groups = [],[]
    study.mkdir(parents=True,exist_ok=True)
    for case in panel["cases"]+panel["multi_record"]:
        selected=sample(records,case)
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            store=seed(folder,selected)
            first=discover_numeric(store)
            second=discover_numeric(RamAdmissions(folder))
            links=first["registered"]
            replay_clean=(not second["registered"] and len(second["existing"])==len(links))
            if "expected_maximal_sites" in case:
                ok,reason,proof=link_checks(links,selected,case)
                rows.append(dict(id=case["id"],title=case["title"],correct=ok and replay_clean,reason=reason,
                                 expected_sites=case["expected_maximal_sites"],registered=links,
                                 independent_proofs=proof,rejected=first.get("rejected"),restart_idempotent=replay_clean))
            else:
                groups.append(dict(id=case["id"],correct=group_grade(links,selected,case) and replay_clean,
                                   registered=links,rejected=first.get("rejected"),restart_idempotent=replay_clean))
    with TemporaryDirectory() as temp:
        runtime=runtime_checks(records,Path(temp))
    return dict(panel_sha256=SEAL,oracle=oracle(),rows=rows,groups=groups,runtime=runtime,
                learner_sha256={n:digest(ROOT/"scripts"/n) for n in ("moc_dendrite_numeric.py",)})


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("oracle","evaluate"))
    parser.add_argument("--out",type=Path,default=STUDY)
    args=parser.parse_args()
    if args.action=="oracle":
        result=oracle()
        write_durable(args.out/"oracle.json",result)
        print(len(result["sites"]), "typed sites independently verified")
    else:
        dest=args.out/"evaluation.json"
        if dest.exists():
            raise ValueError("Preserve the first measured output; use a fresh directory for repeats")
        result=evaluate(args.out)
        write_durable(dest,result)
        print([(r["id"],r["correct"]) for r in result["rows"]+result["groups"]])
