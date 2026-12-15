"""Independent checks on specific claims in the observed teacher answers."""
import ast
import cmath
import json
import math
from pathlib import Path
import re
from unittest.mock import Mock


HERE = Path(__file__).resolve().parent


def source(folder, ordinal):
    return json.loads((folder / "batch" / f"row-{ordinal}.json").read_bytes())


def database_check(answer):
    # Execute only the tiny function in the inspected first code block. Its
    # syntax is restricted to names, a string construction and one mock call.
    block = re.search(r"```python\s*\n(.*?)```", answer, flags=re.S)
    if not block:
        return {"verified": False, "reason": "No Python function in a fenced block."}
    tree = ast.parse(block[1])
    allowed = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Assign, ast.Return, ast.JoinedStr,
               ast.FormattedValue, ast.Constant, ast.Name, ast.Load, ast.Store, ast.Call, ast.Attribute)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    if (len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef) or
            any(not isinstance(n, allowed) for n in ast.walk(tree)) or
            len(calls) != 1 or ast.unparse(calls[0].func) != "db.create_collection" or
            any(n.attr != "create_collection" for n in ast.walk(tree) if isinstance(n, ast.Attribute))):
        return {"verified": False, "reason": "Function outside the audited mock-call subset."}
    namespace = {"__builtins__": {"str": str}}
    exec(compile(tree, "<archived teacher helper>", "exec"), namespace)
    fn = namespace[tree.body[0].name]
    trials = []
    for name in ("paper", "receipts", "Q4_2026"):
        db = Mock(spec=["create_collection"])
        result = fn(db, name)
        db.create_collection.assert_called_once_with(name + "_collection")
        trials.append({"name": name, "same_object": result is db.create_collection.return_value})
    return {"verified": all(row["same_object"] for row in trials), "trials": trials}


def branch_loop(center, radius, count=1024):
    values = []
    for step in range(count + 1):
        z = center + radius * cmath.exp(2j * math.pi * step / count)
        value = cmath.sqrt((z*z + 1) / (z*z - 1))
        if values and abs(-value-values[-1]) < abs(value-values[-1]):
            value = -value
        values.append(value)
    ratio = values[-1]/values[0]
    return {"center_imaginary": center.imag, "radius": radius, "steps": count,
            "relative_end_real": ratio.real, "relative_end_imaginary": ratio.imag,
            "returns_with_opposite_sign": abs(ratio+1) < 1e-10}


def main():
    ticket = source(HERE,82)["answer"]
    charity = source(HERE,84)["answer"].lower()
    branches = source(HERE,85)["answer"]
    alternative = r"[-1,\infty]"
    result = {
        "82": {"expected": (200+3*200)*25,
               "amounts_matched": all(x in ticket for x in ("$5,000", "$15,000", "$20,000"))},
        "83": database_check(source(HERE,83)["answer"]),
        "84": {"sentences":len(re.findall(r"[.!?](?:\s|$)",charity)),
               "present_keywords":[w for w in ("budget","schedule","donations","volunteers","marketing") if w in charity]},
        "85": {"alternative_found_in_answer":alternative in branches,
               "continuous_square_root_around_uncut_zero":[branch_loop(center,radius)
                   for center in (1j,-1j) for radius in (.05,.1)]},
    }
    for num, expected, expression in ((89, (-1111)%9, "-1111 modulo 9"),(96, 35-math.ceil(.8*35), "35 minus minimum passing count")):
        record=source(HERE/"89-96",num)
        result[str(num)]={"expected":expected,"calculation":expression,"source_answer":record["answer"]}
    (HERE/"teacher-audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2) + "\n")


if __name__ == "__main__":
    main()
