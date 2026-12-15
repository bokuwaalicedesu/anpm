"""Run article image examples on a local vision-capable llama.cpp endpoint."""
import argparse
import base64
import hashlib
import html
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request, urlopen

ARTICLE = "https://raw.githubusercontent.com/huggingface/blog/6ac82d0f6e0a1a3bb23ac11b50b41622adb61a00/inkling2mini.md"
ARTICLE_SHA = "66b98792dfa8f7fb8d3a7e59accca22a3da469959798ad319564684e295025af"
ASSETS = "https://huggingface.co/buckets/huggingface-projects/inkling-2-mini-release-assets/resolve/"
IMAGES = {
    "napkin": ("napkin-to-app/napkin-sketch.png", "31e321ff01f74aeaadae807fbbe57f915c7ed0c6db813f0b77d955fc30f3cea4"),
    "painting": ("starry-night/reference.png", "e8ec4da8f99fb8ddf8b432b2531e33012dfada7208c318cd93972560ea18185f"),
}


def asset(cache, name, url, expected):
    file = cache / name
    raw = file.read_bytes() if file.exists() else urlopen(url, timeout=40).read()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Unexpected source fingerprint: " + name)
    if not file.exists():
        file.write_bytes(raw)
    return raw


def demo_prompt(article, heading):
    section = article.split("#### " + heading, 1)[1]
    body = re.search(r"<blockquote><p>(.*?)</p></blockquote>", section, re.S).group(1)
    return html.unescape(re.sub(r"</?code>", "", body))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--endpoint", default="http://127.0.0.1:18773")
    ap.add_argument("--cache", type=Path, default=Path.home()/".cache/anpm/inkling-article")
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    args.cache.mkdir(parents=True, exist_ok=True)
    client = build_opener(ProxyHandler({}))
    props = json.load(client.open(args.endpoint+"/props", timeout=10))
    if not props.get("modalities", {}).get("vision"):
        raise ValueError("The requested server has no image input.")
    article = asset(args.cache, "blog.md", ARTICLE, ARTICLE_SHA).decode()
    trials = [("describe", "napkin", "What is in this image?", 384),
              ("napkin-to-app", "napkin", demo_prompt(article, "Napkin to App"), 4050),
              ("living-painting", "painting", demo_prompt(article, "Starry Night, Alive"), 4050)]
    rows = []
    for name, image_name, prompt, budget in trials:
        path, digest = IMAGES[image_name]
        image = asset(args.cache, Path(path).name, ASSETS + path, digest)
        data_url = "data:image/png;base64," + base64.b64encode(image).decode()
        messages = [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": data_url}}, {"type": "text", "text": prompt}]}]
        if name != "describe":
            messages.insert(0, {"role": "system", "content": "One-turn coding trial. The referenced image is attached. File and browser tools are unavailable in this turn. Return the complete HTML in your response."})
        payload = {"model": props["model_alias"], "messages": messages, "temperature": 0,
                   "seed": 42, "max_tokens": budget, "cache_prompt": False, "stream": False}
        begin = time.perf_counter()
        row = {"trial":name, "image_url":ASSETS+path, "image_sha256":digest, "requested_tokens":budget,
               "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(), "one_turn":True}
        try:
            req = Request(args.endpoint+"/v1/chat/completions", json.dumps(payload).encode(),{"Content-Type":"application/json"})
            with client.open(req, timeout=240) as response:
                out = json.load(response)
            choice = out["choices"][0]
            answer = choice["message"].get("content") or ""
            row.update(stop=choice["finish_reason"], usage=out.get("usage"), timings=out.get("timings"), response_chars=len(answer))
            if name == "describe":
                row["answer"] = answer
            else:
                page = re.search(r"(?:<!doctype\s+html[^>]*>\s*)?<html\b.*", answer, flags=re.I|re.S)
                if page:
                    body = re.split(r"(?<=</html>)|\x60{3}",page.group(),maxsplit=1,flags=re.I)[0]
                    is_complete = bool(re.search(r"</html>\s*$", body, flags=re.I))
                    dest = args.output/(name+(".html" if is_complete else ".partial.txt"))
                    dest.write_text(body, encoding="utf-8")
                    row.update(artifact=dest.name, closing_html=is_complete)
                else:
                    (args.output/(name+".txt")).write_text(answer)
        except HTTPError as exc:
            row.update(http_status=exc.code, error=exc.read().decode(errors="replace")[:2000])
        row["wall_ms"] = round((time.perf_counter()-begin)*1000, 2)
        rows.append(row)
        (args.output / "results.json").write_text(json.dumps({"modalities":props["modalities"],"trials":rows},indent=2)+"\n")
        print(name, row.get("stop"), row.get("usage"), row.get("artifact"), row.get("wall_ms"),row.get("error", ""), flush=True)


if __name__ == "__main__":
    main()
