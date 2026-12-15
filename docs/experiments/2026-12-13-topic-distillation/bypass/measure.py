"""Native-only comparison of a loose-item price and a price for the whole strip."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter_ns

from path_native_client import ask

HERE = Path(__file__).resolve().parent
SOURCE = (
    "In this fictional shop a tessel is a sleeve of seven identical loose items. "
    "A sleeve is also called a strip. Read the stated price basis in each question. "
    "End with the total in US dollars."
)
CASES = (
    ("individual", "I’m buying 5 tessels. Each loose item costs $1.60. What will I pay?", 5600),
    ("strip", "I’m buying 5 tessels. Each strip costs $1.60. What will I pay?", 800),
)


def run(case, prompt, expected, phase):
    outfile = HERE / f"{case}-{phase}.json"
    messages = [{"role": "system", "content": SOURCE}, {"role": "user", "content": prompt}]
    if outfile.exists():
        prior = json.loads(outfile.read_bytes())
        if prior["messages"] != messages or prior["expected_cents"] != expected:
            raise RuntimeError("A different control is already recorded")
        return
    t = perf_counter_ns()
    answer = ask(
        prompt,
        namespace="tessel-wording-native-baseline",
        mode="control",
        base_url="http://127.0.0.1:18769",
        pieces=False,
        save=False,
        max_tokens=1024,
        messages=messages,
    )
    elapsed_ms = (perf_counter_ns() - t) / 1e6
    if answer["response_model"] != "anpm-inkling-2-mini" or answer["route"] != "inkling":
        raise RuntimeError("Unexpected teacher")
    amounts = re.findall(r"\$\s*(\d+(?:\.\d{1,2})?)\b", answer["answer"])
    amount = int(100 * Decimal(amounts[-1])) if amounts else None
    record = dict(
        phase=phase,
        messages=messages,
        messages_sha256=sha256(json.dumps(messages).encode()).hexdigest(),
        expected_cents=expected,
        last_dollar_amount_cents=amount,
        correct=amount == expected and answer["finish_reason"] != "limit",
        wall_ms=elapsed_ms,
        trace=answer,
    )
    with outfile.open("x") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    print(case, phase, record["correct"], round(elapsed_ms, 2), flush=True)


if __name__ == "__main__":
    for name, prompt, expected in CASES:
        for phase in ("warmup", "scored"):
            run(name, prompt, expected, phase)
