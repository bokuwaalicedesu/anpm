"""Ordinary local Inkling adapter shared by curriculum training and bypass controls."""

from hashlib import sha256
from time import perf_counter_ns

from path_native_client import ask

POLICY = (
    "Answer the user's question. If the calculation is fully specified, respond with exactly two lines. "
    "On line one write USD followed by the final monetary amount. On line two show the arithmetic equation. "
    "Use the original input numbers on the left of the equals sign, ordinary +, -, *, / and parentheses "
    "as needed, and the final number on the right. Do not add currency symbols to the arithmetic expression. "
    "If the request is ambiguous or incomplete, ask for clarification instead."
)


AMOUNT_POLICY = (
    "Give the final price as USD followed by the amount with two decimal places. "
    "Use one line. If information is missing, ask for clarification."
)


def teacher(example, endpoint=None, *, policy=POLICY):
    prompt = example["prompt"]
    start = perf_counter_ns()
    run = ask(
        prompt,
        mode="control",
        namespace="continual-composition",
        base_url=endpoint,
        messages=[{"role": "system", "content": policy}, {"role": "user", "content": prompt}],
        chat_kwargs={"anpm_clock_supplied": True},
        max_tokens=2048,
        pieces=False,
        save=False,
    )
    if run["native"]["route"] != "inkling" or run["engine_timings"]["cache_n"] != 0:
        raise RuntimeError("Unexpected neural route or prompt-cache reuse")
    result = {
        key: run[key]
        for key in (
            "id",
            "created_at",
            "route",
            "answer",
            "finish_reason",
            "prompt_rows",
            "decode_rows",
            "engine_timings",
            "rendered_prompt",
        )
    }
    result["positions"] = result["prompt_rows"] + result["decode_rows"]
    result["prompt_ids_sha256"] = sha256(str(run["native"]["prompt_ids"]).encode()).hexdigest()
    result["output_ids_sha256"] = sha256(
        str([x["token_id"] for x in run["tokens"]]).encode()
    ).hexdigest()
    result["elapsed_ms"] = (perf_counter_ns() - start) / 1e6
    return result
