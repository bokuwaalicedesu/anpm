"""Ask the local teacher to translate its visible answer into a bounded typed DAG."""
import json
import time
from urllib.request import Request, ProxyHandler, build_opener

from moc_grounded_ops import GROUND_OPS, SCHEMA

# The selector exposes a domain's input contract and output type. The teacher
# selects the operations and supplies every operand reference in its response.
OUTPUTS = {"retail": "Receipt", "oven": "Oven report", "temperature": "Conversion",
           "museum": "Tabbed page", "calendar": "Ticket", "radio": "Radio script"}


def propose(binding, teacher_answer, endpoint, *, max_tokens=-1):
    reverse = binding["domain"] == "temperature" and binding.get("source_unit") == "F"
    target = "Reverse conversion" if reverse else OUTPUTS[binding["domain"]]
    # Include the complete installed vocabulary so that choices and wires are
    # auditable; no example graph or correct graph for a particular case is sent.
    vocabulary = "\n".join(f"{name}({', '.join(inputs)}) -> {out}"
                            for name, (inputs, out) in GROUND_OPS.items())
    system = (
        "Compile the visible answer into the smallest reusable array of instructions in topological order. "
        "Use this exact typed vocabulary. An input reference is a ZERO-BASED INDEX of an earlier instruction "
        "with the required output type. The first node is 0. List operands in signature order. Share identical "
        "nodes. Sources take an empty inputs list. Return only JSON with a nodes array. The last node produces "
        "the requested output. Do not store this instance's answer or values. "
        "For subtraction, first_operand reads the minuend indicated on the panel, second_operand the subtrahend.\n"
        + vocabulary)
    msg = ("Requested output type: "+target+"\nUser's original request: "+binding["prompt"]
           +"\nVisible teacher answer:\n"+teacher_answer[:20000])
    item = {"type":"object", "properties":{"op":{"type":"string","enum":list(GROUND_OPS)},
                                            "inputs":{"type":"array","items":{"type":"integer","minimum":0,"maximum":31},"maxItems":3}},
            "additionalProperties":False,"required":["op","inputs"]}
    schema = {"type":"object","properties":{"nodes":{"type":"array","items":item,"minItems":1,"maxItems":32}},
              "required":["nodes"],"additionalProperties":False}
    payload = {"model":"anpm-inkling-2-mini","temperature":0,"seed":42,"max_tokens":max_tokens,"cache_prompt":False,
               "messages":[{"role":"system","content":system},{"role":"user","content":msg}],
               "response_format":{"type":"json_schema","json_schema":{"name":"node_graph","schema":schema,"strict":True}}}
    client = build_opener(ProxyHandler({}))
    req = Request(endpoint.rstrip("/")+"/v1/chat/completions",json.dumps(payload).encode(),{"Content-Type":"application/json"})
    start = time.perf_counter()
    with client.open(req,timeout=2400) as f:
        raw = json.load(f)
    choice = raw["choices"][0]
    answer = choice["message"].get("content") or ""
    stats = {"usage":raw.get("usage",{}),"timings":raw.get("timings",{}),"finish":choice["finish_reason"],
             "answer":answer,"elapsed_ms":(time.perf_counter()-start)*1000,
             "system":system,"user":msg}
    try:
        nodes = json.loads(answer)["nodes"]
        return {"schema":SCHEMA,"nodes":nodes,"output":len(nodes)-1}, stats
    except (TypeError, ValueError, KeyError):
        return None, stats
