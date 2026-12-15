"""Apply narrow, inspectable checks to previously collected Inkling article outputs."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path


def read_cases(folder):
    native = folder / "native.json"
    data = json.loads(native.read_text())
    return {case["case"]: case for case in data["requests"]}, sha256(
        native.read_bytes()
    ).hexdigest()


def weather_checks(cases, prefix, celsius):
    first = cases[prefix + "-call"]
    final = cases.get(prefix + "-answer", {})
    arguments = first.get("tool_fixture", {}).get("input", {})
    text = final.get("visible") or ""

    def reports(number, unit):
        return bool(
            re.search(rf"\b{number}(?:\.0+)?\s*°\s*{unit}\b", text, re.IGNORECASE)
        )

    facts = {
        "one_native_call": len(first.get("tool_calls", [])) == 1
        and first["finish_reason"] == "tool_calls",
        "allowlisted_function": next(
            (call["function"]["name"] for call in first["tool_calls"]), None
        )
        == "get_current_temperature",
        "arguments": arguments == {"location": "Paris, France", "unit": "celsius"},
        "fixture": first.get("tool_fixture", {}).get("return_value") == celsius,
        "eog_final": final.get("stop_type") == "eos",
        "final_celsius": reports(celsius, "C"),
    }
    if prefix == "transfer":
        facts.update(
            final_fahrenheit=reports(50, "F"),
            formula_and_substitution=bool(
                re.search(r"9\s*/\s*5", text)
                and re.search(r"\+\s*32", text)
                and re.search(r"10(?:\.0)?\s*[×*]\s*1\.8", text)
            ),
        )
    return facts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    base, primary_sha = read_cases(args.study / "text-tools-code")
    transfer, transfer_sha = read_cases(args.study / "temperature-transfer")
    text = (base["sky"]["visible"] or "").casefold()
    checks = {
        "sky": {
            "eog": base["sky"]["stop_type"] == "eos",
            "names_rayleigh": "rayleigh" in text,
            "air_molecules": "air molecules" in text,
            "shorter_wavelengths": "shorter wavelength" in text,
        },
        "multiply": {
            "eog": base["multiply"]["stop_type"] == "eos",
            "exact_integer": base["multiply"]["visible"].strip() == str(17 * 24),
        },
        "paris_fixture": weather_checks(base, "weather", 22),
        "changed_input_multi_step": weather_checks(transfer, "transfer", 10),
    }
    for name in ("plant", "shader"):
        row = base[name]
        checks[name] = {
            "eog": row["stop_type"] == "eos",
            "complete_html_document": row["static_checks"]["html_open"]
            and row["static_checks"]["html_close"],
            "script_returned": row["static_checks"]["script_open"]
            and row["static_checks"]["script_close"],
        }
    result = {
        "primary_native_sha256": primary_sha,
        "transfer_native_sha256": transfer_sha,
        "method": "Literal checks on expected numeric results, explicit function name/arguments, observed fixture, and textual content. Physics keyword checks are limited; code structure does not establish functionality. No browser test was possible for the incomplete or absent primary artifacts.",
        "checks": checks,
    }
    with args.output.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print({name: all(outcome.values()) for name, outcome in checks.items()})


if __name__ == "__main__":
    main()
