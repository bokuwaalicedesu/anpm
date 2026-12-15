"""Check public pilot answers using the predeclared independent arithmetic and code probes."""

import argparse
import ast
import json
import re
import resource
import subprocess
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUBRIC = ROOT / "benchmarks/external-curriculum/smoltalk-grading-v1.json"
PILOT = ROOT / "benchmarks/external-curriculum/smoltalk-pilot-v1.json"
RUBRIC_SHA = "550d0670d0af43baf75a46f0f6705bcd460de8875e69b896e3fd034f163f51c6"
PILOT_SHA = "7d5d2830aaa7d713f43d73772ca8a023b313075ea03fff35ea487dcd9da56952"
CODE = re.compile(r"```(?:python|py)?[ \t]*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)
BUILTINS = {
    "print": print,
    "sum": sum,
    "len": len,
    "isinstance": isinstance,
    "int": int,
    "float": float,
    "list": list,
    "abs": abs,
}
PERMITTED = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.Assign,
    ast.AugAssign,
    ast.Expr,
    ast.Return,
    ast.If,
    ast.IfExp,
    ast.For,
    ast.Pass,
    ast.List,
    ast.Tuple,
    ast.Subscript,
    ast.ListComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Mod,
    ast.UnaryOp,
    ast.USub,
    ast.Not,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.Gt,
    ast.LtE,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.Call,
)


def numerical_verdict(answer, expected):
    # Inspect the end of the visible answer; an intermediate occurrence of the expected number earns no credit.
    tail = answer.strip()[-240:].replace(r"\,", " ")
    tail = re.sub(r"\\(?:boxed|text(?:bf)?|mathrm|mathbf)\{", "", tail)
    tail = re.sub(r"[\\${}\[\]()_*]", "", tail)
    found = re.search(
        r"(?<![.\d])(-?\d+(?:\.\d+)?)(?:\s*(?:miles (?:per|an) hour|mph))?\s*[.!]*\s*$", tail, re.IGNORECASE
    )
    if not found:
        return {
            "outcome": "ungraded",
            "reason": "No unambiguous supported final numeric form",
            "final_excerpt": answer[-160:],
        }
    value = float(found[1])
    return {"outcome": "passed" if value == expected else "failed", "parsed_final_value": value}


def run_code(answer, rule):
    blocks = CODE.findall(answer) or [answer]
    candidates = []
    for text in blocks:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for fn in tree.body:
            if isinstance(fn, ast.FunctionDef) and (
                fn.name == rule["entry_point"]
                or (rule["entry_point"] == "single one-argument function" and len(fn.args.args) == 1)
            ):
                candidates.append(fn)
    if len(candidates) != 1:
        raise ValueError("Could not identify exactly one requested function")
    fn = candidates[0]
    if (
        fn.decorator_list
        or fn.args.defaults
        or fn.args.kwonlyargs
        or fn.args.vararg
        or fn.args.kwarg
        or fn.args.posonlyargs
    ):
        raise ValueError("Only plain positional functions are supported")
    fn.returns = None
    for arg in fn.args.args:
        arg.annotation = None
    module = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    nodes = list(ast.walk(module))
    if len(nodes) > 220 or any(not isinstance(n, PERMITTED) for n in nodes):
        raise ValueError("Candidate uses syntax outside the grading expression subset")
    if sum(isinstance(n, ast.FunctionDef) for n in nodes) != 1:
        raise ValueError("Nested functions are outside the grading subset")
    if any(
        not isinstance(n.func, ast.Name) or n.func.id not in BUILTINS
        for n in nodes
        if isinstance(n, ast.Call)
    ):
        raise ValueError("Only the grading builtins may be called")
    if any(
        (isinstance(n, ast.Name) and n.id.startswith("__"))
        or (isinstance(n, ast.arg) and n.arg.startswith("__"))
        for n in nodes
    ):
        raise ValueError("Unsupported special name")
    if any(
        isinstance(n, ast.Constant) and not isinstance(n.value, (str, int, float, bool, type(None)))
        for n in nodes
    ):
        raise ValueError("Unsupported literal")
    namespace = {"__builtins__": dict(BUILTINS)}
    exec(compile(module, "<graded arithmetic function>", "exec"), namespace)  # noqa: S102 (allowlisted AST in isolated worker)
    rows = []
    for item in rule["probes"]:
        output = StringIO()
        try:
            with redirect_stdout(output):
                value = namespace[fn.name](*item["args"])
            correct = (
                type(value) in (int, float) and value == item["result"]
                if type(item["result"]) is int
                else isinstance(value, list)
                and len(value) == 1
                and type(value[0]) is int
                and value == item["result"]
            )
            passed = correct and (not item.get("expects_message") or bool(output.getvalue().strip()))
            actual = repr(value)[:160]
        except (
            ArithmeticError,
            IndexError,
            KeyError,
            MemoryError,
            NameError,
            TypeError,
            ValueError,
        ) as exc:
            passed = False
            actual = type(exc).__name__
        rows.append(
            {**item, "actual": actual, "printed": output.getvalue().strip()[:160], "passed": passed}
        )
    return {
        "outcome": "passed" if all(q["passed"] for q in rows) else "failed",
        "function": fn.name,
        "has_docstring": bool(ast.get_docstring(fn)),
        "checks": rows,
    }


def isolated_code(answer, rule):
    cmd = [sys.executable, "-I", "-S", str(Path(__file__).resolve()), "--worker"]
    try:
        child = subprocess.run(
            cmd,
            input=json.dumps({"answer": answer, "rule": rule}),
            capture_output=True,
            check=False,
            text=True,
            timeout=4,
        )
        if child.returncode == 0:
            return json.loads(child.stdout)
    except subprocess.TimeoutExpired:
        pass
    return {"outcome": "ungraded", "reason": "The restricted worker exceeded its grading budget or failed"}


def run(study):
    if (
        sha256(PILOT.read_bytes()).hexdigest() != PILOT_SHA
        or sha256(RUBRIC.read_bytes()).hexdigest() != RUBRIC_SHA
    ):
        raise ValueError("Source or independent grading fixture changed")
    rules = json.loads(RUBRIC.read_bytes())["cases"]
    results = []
    for item in json.loads(PILOT.read_bytes())["examples"]:
        rec = study / "observations" / (item["id"] + ".json")
        data = json.loads(rec.read_bytes())
        if data["prompt"] != item["prompt"] or data["source_id"] != item["id"]:
            raise ValueError(f"The teacher observation does not match the frozen stimulus: {rec}")
        visible = data["answer"]
        rule = rules.get(item["id"])
        if data["finish_reason"] != "eos":
            result = {"outcome": "ungraded", "reason": "The teacher response did not reach its normal stop"}
        elif rule is None:
            result = {
                "outcome": "ungraded",
                "reason": "Greeting exposure control; no unique reference answer",
            }
        elif "probes" in rule:
            result = isolated_code(visible, rule)
        else:
            result = numerical_verdict(visible, rule["expected"])
        results.append({"id": item["id"], "answer_sha256": sha256(visible.encode()).hexdigest(), **result})
    report = {
        "rubric_sha256": RUBRIC_SHA,
        "source_manifest_sha256": PILOT_SHA,
        "method": "Score the visible final arithmetic value and the actual returned pure function on fixed executable probes. The restricted worker checks an allowlisted AST before execution. Unsupported syntax is ungraded. Greeting inputs have no reference grade. Code metadata records presence of a docstring, not prose quality.",
        "results": results,
    }
    (study / "source-answer-grades.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    for row in results:
        print(row["id"], row["outcome"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        resource.setrlimit(resource.RLIMIT_AS, (96 * 1024**2, 96 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
        payload = json.load(sys.stdin)
        try:
            print(json.dumps(run_code(payload["answer"], payload["rule"])))
        except (ValueError, TypeError, OverflowError) as exc:
            print(json.dumps({"outcome": "ungraded", "reason": str(exc)}))
    else:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument("study", type=Path)
        run(p.parse_args().study)
