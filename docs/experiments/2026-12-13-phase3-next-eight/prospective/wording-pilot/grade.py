"""Read the six immutable teacher responses and score their explicit final-result claims."""

from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent


def main():
    rows = []
    offline = json.loads((HERE / "offline.json").read_bytes())
    for probe in offline["rows"]:
        case = probe["case"]
        response = json.loads((HERE / f"{case['id']}-solution.json").read_bytes())["response"]
        # The prescribed output contract labels literal integers. Preserve
        # every occurrence, including an integer immediately followed by prose.
        claims = [int(x) for x in re.findall(r"\bRESULT\s*=\s*([+-]?\d+)",response["answer"],re.I)]
        expected = case["expected"]
        rows.append(dict(id=case["id"],oracle=expected,explicit_claims=claims,
                         terminal_correct=bool(claims) and claims[-1]==expected,
                         all_explicit_results_agree=bool(claims) and all(x==expected for x in claims),
                         production_extraction=case["observed"],bound_dimensions=case["binder"],
                         route=probe["status"],offline_ms=probe["ms"]))
    (HERE / "grade.json").write_text(json.dumps({"rows":rows,"socket_attempts":offline["socket_attempts"]},
                                               ensure_ascii=False,indent=2)+"\n")
    print([(r["id"],r["explicit_claims"]) for r in rows])


if __name__ == "__main__":
    main()
