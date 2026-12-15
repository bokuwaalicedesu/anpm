"""Exercise default generation and the removed replay API over the running local server."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
import uuid

from inkling import ALIAS, NoRedirect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:18769")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(path, body=None):
        encoded = None if body is None else json.dumps(body).encode()
        req = Request(args.url.rstrip("/") + path, data=encoded, headers={"Content-Type":"application/json"})
        try:
            with opener.open(req, timeout=90) as response:
                return response.status, json.load(response)
        except HTTPError as failure:
            return failure.code, json.load(failure)

    def require(condition, message):
        if not condition:
            raise RuntimeError(message)

    unit = "/v1/chat/completions"
    props = request("/props")
    require(props[0] == 200 and props[1].get("anpm_runtime") == "inkling-observer-v1",
            "Unexpected backend identity")
    q = {"model": ALIAS, "messages":[{"role":"user","content":"what day is today"}],
         "max_tokens":256,"temperature":0,"seed":42,"cache_prompt":False,"verbose":True,"return_tokens":True}
    data = {"runtime":props[1]["anpm_runtime"], "cases":[]}
    old = Path(os.environ.get("XDG_STATE_HOME",Path.home()/".local/state"))/"anpm/native-paths.anpm"

    def store_state():
        if not old.exists():
            return None
        return {"bytes":old.stat().st_size, "mtime_ns":old.stat().st_mtime_ns,
                "sha256":hashlib.sha256(old.read_bytes()).hexdigest()}

    before = store_state()
    for mode in (None,None,"control","auto","replay"):
        body = q.copy()
        if mode is not None:
            body.update(anpm_mode=mode, anpm_request_id=uuid.uuid4().hex)
        status, result = request(unit, body)
        row = {"mode_sent":mode,"status":status}
        if mode in (None,"control"):
            require(status == 200, str(result))
            record = result.get("anpm",{})
            require(record.get("route")=="inkling" and record.get("runtime")==props[1]["anpm_runtime"],
                    "Native route metadata unavailable")
            require(record["prompt_rows"] > 0 and record["decode_rows"] > 0 and record["recorded"] is False,
                    "Expected both prefill and decode on the ordinary path")
            require(record["before"]["paths"]==record["after"]["paths"]==0, "Unexpected token store")
            finish = result["choices"][0]["finish_reason"]
            require(finish == "stop" and result["__verbose"]["stop_type"] == "eos",
                    "The end-to-end replay regression probe requires a complete EOG path")
            row.update(record, finish_reason=finish, stop_type=result["__verbose"]["stop_type"],
                       answer=result["choices"][0]["message"]["content"], sampled_ids=result["__verbose"]["tokens"])
        else:
            require(status == 400 and "only supports ordinary inference" in result["error"]["message"],
                    "Legacy mode was not explicitly rejected")
            row.update(error=result["error"]["message"])
        data["cases"].append(row)
    first, repeat = data["cases"][:2]
    require(first["prompt_ids"] == repeat["prompt_ids"] and first["sampled_ids"] == repeat["sampled_ids"],
            "Expected identical rendered context and completed greedy outputs")
    status, tokens = request("/tokenize", {"content":"what day is today"})
    require(status==200 and bool(tokens["tokens"]), "Missing native tokenizer")
    data["tokenizer_ids"] = tokens["tokens"]
    after = store_state()
    require(before == after, "Archival graph changed during observation-only checks")
    data["archived_store_before"] = before
    data["archived_store_after"] = after
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    for r in data["cases"]:
        print(r["mode_sent"], r["status"], r.get("prompt_rows"), r.get("decode_rows"))
    print("Native token IDs:", data["tokenizer_ids"], "Archive unchanged:", before==after)


if __name__ == "__main__":
    main()
