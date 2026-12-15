"""Reproduce the text and tool probes from the Hugging Face Inkling 2 Mini article."""

import argparse
import datetime as dt
import json
import re
import time
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener, urlopen

REV = "6ac82d0f6e0a1a3bb23ac11b50b41622adb61a00"
SOURCE = f"https://raw.githubusercontent.com/huggingface/blog/{REV}/inkling2mini.md"
SHA = "66b98792dfa8f7fb8d3a7e59accca22a3da469959798ad319564684e295025af"
ENDPOINT = "http://127.0.0.1:18769"
TOOL = {
    "type": "function",
    "function": {
        "name": "get_current_temperature",
        "description": "Get the current temperature at a location.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City, Country"},
                "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]},
            },
            "required": ["location", "unit"],
        },
    },
}


def get_prompts(article_path):
    raw = (
        article_path.read_bytes()
        if article_path
        else urlopen(SOURCE, timeout=30).read()
    )
    if sha256(raw).hexdigest() != SHA:
        raise ValueError("Pinned article SHA-256 mismatch")
    src = raw.decode()
    header = src.split("Show shared flythrough prompt", 1)[1]
    shader = re.search(
        r"<blockquote><p>(.*?)</p></blockquote>", header, re.DOTALL
    ).group(1)
    return {
        "sky": re.search(r'"text": "(Why is .*?\?)"', src).group(1),
        "multiply": re.search(r'"content": "(What is 17 .*?\?)"', src).group(1),
        "weather": re.search(r'"content": "(Hey, .*?Paris .*?\?)"', src).group(1),
        "plant": re.search(r"prompt: \"(.*?)”", src).group(1),
        "shader": unescape(re.sub(r"</?code>", "", shader)),
    }


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def compact_response(result):
    choice = result["choices"][0]
    msg = choice["message"]
    observed = result.get("anpm", {})
    trace = result.get("__verbose", {})
    return {
        "id": result["id"],
        "finish_reason": choice["finish_reason"],
        "stop_type": trace.get("stop_type"),
        "visible": msg.get("content"),
        "tool_calls": msg.get("tool_calls", []),
        "usage": result.get("usage"),
        "timings": result.get("timings", trace.get("timings")),
        "route": observed.get("route"),
        "request_id": observed.get("request_id"),
        "prompt_rows": observed.get("prompt_rows"),
        "decode_rows": observed.get("decode_rows"),
        "had_reasoning": bool(msg.get("reasoning_content")),
        "rendered_clock_leaked": "Current local calendar date in "
        in trace.get("prompt", ""),
        "rendered_effort": re.findall(
            r"Thinking effort level: ([0-9.]+)", trace.get("prompt", "")
        ),
    }


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.opens = []
        self.closes = []
        self.resource_refs = []

    def handle_starttag(self, tag, attrs):
        self.opens.append(tag)
        self.resource_refs.extend(
            value
            for key, value in attrs
            if key in ("src", "href")
            and value
            and value.startswith(("http:", "https:", "//"))
        )

    def handle_endtag(self, tag):
        self.closes.append(tag)


def code_checks(text):
    parser = Structure()
    parser.feed(text or "")
    return {
        "html_open": "html" in parser.opens,
        "html_close": "html" in parser.closes,
        "script_open": "script" in parser.opens,
        "script_close": "script" in parser.closes,
        "canvas_tag": "canvas" in parser.opens,
        "external_src_or_href": parser.resource_refs,
        "runtime_or_visual_checks": False,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--article", type=Path, help="Optional copy of the pinned source Markdown."
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--compact-code",
        action="store_true",
        help="Retry the two code briefs with a text-delivery and size contract.",
    )
    mode.add_argument(
        "--continue-code",
        type=Path,
        help="Continue the visible incomplete documents from a compact-code evidence directory.",
    )
    ap.add_argument("--endpoint", default=ENDPOINT, help="Local llama.cpp base URL.")
    mode.add_argument(
        "--transfer-only",
        action="store_true",
        help="Run the separately labelled changed-temperature composition test.",
    )
    ap.add_argument(
        "--output", type=Path, required=True, help="New evidence directory."
    )
    args = ap.parse_args()
    code_mode = bool(args.compact_code or args.continue_code)
    prompts = get_prompts(args.article)
    args.output.mkdir(parents=True, exist_ok=False)
    op = build_opener(ProxyHandler({}))
    with op.open(args.endpoint + "/props", timeout=10) as f:
        props = json.load(f)
    if code_mode:
        if (
            "Inkling-2-Mini-8GB-32K.gguf" not in props["model_path"]
            or props["default_generation_settings"]["n_ctx"] < 6000
        ):
            raise ValueError(
                "Compact-code trials require the study GGUF in a clean context of at least 6000 tokens"
            )
    elif props.get("anpm_runtime") != "inkling-observer-v1":
        raise ValueError(
            "Primary and transfer runs require the native observation engine"
        )
    report = {
        "source": SOURCE,
        "source_sha256": SHA,
        "utc": dt.datetime.now(dt.UTC).isoformat(),
        "endpoint": args.endpoint,
        "runtime": props.get("anpm_runtime", "ordinary llama.cpp"),
        "model": props["model_path"],
        "context": props["default_generation_settings"]["n_ctx"],
        "modalities": props["modalities"],
        "build": props["build_info"],
        "seed": 42,
        "temperature": 0,
        "prompt_cache": False,
        "method": "One ordinary nonstreaming request per text case. The weather case can add a second request after a model-emitted tool call. No ANPM routing, admissions, user history, live weather, shell, browser, screenshot tools or filesystem provided to the model. Public prompts are extracted at runtime from the pinned source.",
        "requests": [],
    }

    def ask(name, messages, budget, effort, tools=None):
        kwargs = {"anpm_clock_supplied": True, "reasoning_effort": effort}
        body = {
            "model": props["model_alias"],
            "messages": messages,
            "max_tokens": budget,
            "temperature": 0,
            "seed": 42,
            "cache_prompt": False,
            "chat_template_kwargs": kwargs,
            "verbose": True,
            "anpm_mode": "control",
        }
        if tools:
            body["tools"] = tools
        if code_mode:
            body.pop("anpm_mode")
        req = Request(
            args.endpoint + "/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        t = time.perf_counter()
        row = {
            "case": name,
            "max_tokens": budget,
            "effort": effort,
            "input_sha256": sha256(
                next(m["content"] for m in messages if m["role"] == "user").encode()
            ).hexdigest(),
        }
        if tools:
            row["tool_schema"] = tools
        try:
            with op.open(req, timeout=180) as f:
                raw = json.load(f)
        except HTTPError as e:
            row.update(
                status=e.code,
                error=e.read(4096).decode(errors="replace"),
                elapsed_ms=(time.perf_counter() - t) * 1000,
            )
        else:
            row.update(
                status=200,
                elapsed_ms=(time.perf_counter() - t) * 1000,
                **compact_response(raw),
            )
        report["requests"].append(row)
        save(args.output / "native.json", report)
        print(
            name,
            row.get("finish_reason"),
            row.get("prompt_rows"),
            row.get("decode_rows"),
            flush=True,
        )
        return row

    def user(case):
        return [{"role": "user", "content": prompts[case]}]

    if args.continue_code:
        primary_path = args.continue_code / "native.json"
        previous = json.loads(primary_path.read_text())
        report["prior_sha256"] = sha256(primary_path.read_bytes()).hexdigest()
        report["method"] = (
            "One bounded continuation for each prior incomplete document having an HTML prefix. Keep the complete visible lines, allow the model to finish the file, remove outer Markdown fences if present. Previously complete files are copied without generation."
        )
        instruction = (
            "Your previous file below ended prematurely. The harness preserved its complete lines and discarded its final partial line. "
            "Continue directly after the last preserved line. Return ONLY the rest of the file. Do not repeat the existing lines. "
            "Finish all necessary JavaScript and close the document. Keep the remaining code short, within 900 tokens."
        )
        report["followup"] = instruction
        for prior in previous["requests"]:
            name = prior["case"]
            old = args.continue_code / (name + ".html")
            if old.exists():
                (args.output / (name + ".html")).write_bytes(old.read_bytes())
                continue
            visible = prior.get("visible") or ""
            start = re.search(r"<!doctype\s+html\s*>", visible, re.IGNORECASE)
            if not start or "\n" not in visible[start.start() :]:
                continue
            prefix = visible[start.start() :].rsplit("\n", 1)[0] + "\n"
            row = ask(
                name,
                [
                    {"role": "system", "content": previous["added_system_message"]},
                    *user(name),
                    {"role": "assistant", "content": prefix},
                    {"role": "user", "content": instruction},
                ],
                2400,
                "none",
            )
            row["preserved_prefix_sha256"] = sha256(prefix.encode()).hexdigest()
            suffix = row.get("visible") or ""
            suffix = re.sub(r"^\s*```(?:html|javascript|js)?\s*\n", "", suffix)
            joined = prefix + suffix
            doc = re.search(
                r"<!doctype\s+html\s*>.*?</html\s*>", joined, re.IGNORECASE | re.DOTALL
            )
            row["static_checks"] = code_checks(joined)
            if doc:
                (args.output / (name + ".html")).write_text(doc[0], encoding="utf-8")
        save(args.output / "native.json", report)
        return
    if args.compact_code:
        instruction = (
            "This is a text-only coding test. The runner will write and test your reply. "
            "Return one complete HTML document, starting with <!DOCTYPE html> and ending with </html>. "
            "Keep the code within 2200 tokens. You have no filesystem or screenshot tool yourself. "
            "Implement the requested behavior and visuals in the document. Return only the file contents."
        )
        report["method"] = (
            "Delivery-adapted second attempt. Original user briefs, added system contract, larger context, one model turn. Artifacts are extracted only if complete."
        )
        report["added_system_message"] = instruction
        for name in ("plant", "shader"):
            row = ask(
                name,
                [{"role": "system", "content": instruction}] + user(name),
                4200,
                "none",
            )
            row["static_checks"] = code_checks(row.get("visible"))
            doc = re.search(
                r"<!doctype\s+html\s*>.*?</html\s*>",
                row.get("visible") or "",
                re.IGNORECASE | re.DOTALL,
            )
            if doc and row["stop_type"] == "eos":
                (args.output / (name + ".html")).write_text(doc[0], encoding="utf-8")
        save(args.output / "native.json", report)
        return
    if args.transfer_only:
        case = "transfer"
        prompts[case] = (
            "Look up the temperature now in Paris, France in Celsius, convert that reading to Fahrenheit, and explain the calculation."
        )
        temperature = 10.0
        report["method"] = (
            "Separate researcher-authored transfer prompt. Same allowlisted weather schema, changed test input, one fresh request and one tool-result turn. Fahrenheit oracle is Celsius times 9/5 plus 32."
        )
        report["transfer_prompt"] = prompts[case]
    else:
        ask("sky", user("sky"), 1024, "high")
        ask("multiply", user("multiply"), 512, "low")
        case = "weather"
        temperature = 22.0
    weather = user(case)
    first = ask(case + "-call", weather, 1024, "low", [TOOL])
    calls = first.get("tool_calls", [])
    if len(calls) == 1:
        call = calls[0]
        fn = call["function"]
        arguments = (
            json.loads(fn["arguments"])
            if isinstance(fn["arguments"], str)
            else fn["arguments"]
        )
        if (
            fn["name"] == "get_current_temperature"
            and set(arguments) == {"location", "unit"}
            and "paris" in arguments["location"].lower()
            and arguments["unit"] == "celsius"
        ):
            first["tool_fixture"] = {
                "input": arguments,
                "return_value": temperature,
                "source": "Fixed study value. No weather lookup.",
            }
            weather += [
                {"role": "assistant", "content": first["visible"], "tool_calls": calls},
                {
                    "role": "tool",
                    "name": fn["name"],
                    "tool_call_id": call["id"],
                    "content": str(temperature),
                },
            ]
            final = ask(case + "-answer", weather, 1024, "low", [TOOL])
            if args.transfer_only:
                final["expected"] = {
                    "celsius": temperature,
                    "fahrenheit": temperature * 9 / 5 + 32,
                }
    if args.transfer_only:
        save(args.output / "native.json", report)
        return
    for name, budget in [("plant", 1792), ("shader", 1664)]:
        row = ask(name, user(name), budget, "none")
        row["static_checks"] = code_checks(row.get("visible"))
    save(args.output / "native.json", report)


if __name__ == "__main__":
    main()
