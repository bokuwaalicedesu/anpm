"""Serve the published retail scope at the desktop entry point, including explicit fallbacks (C++20 libanpm_retail.so)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

from moc_context_links import contract_id
from moc_native_retail import lib as _retail_lib, raise_retail, take_json
from moc_retail_subcall import TARGET

FALLBACK_TOKENS = 2048
FALLBACK_INSTRUCTION = (
    "Use only conditions explicitly established for the buyer. If a condition is unresolved, "
    "give the possible outcomes and what determines which applies. Keep your final answer to two sentences."
)


def fallback_prompt(prompt):
    """Apply the retail response policy after ANPM has decided to abstain."""
    return prompt + " " + FALLBACK_INSTRUCTION


MONEY = re.compile(r"[$€]|\b(?:dollars?|euros?)\b",re.I)
RATE = re.compile(r"\d\s*(?:%|percent\b)",re.I)
OFFER = re.compile(r"\b(?:off|discount|sale|markdown|rebate|coupon|voucher|shopwide|storewide|checkout|offer|eligible|excludes?)\b",re.I)


def source_digest(path):
    return sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=8)
def load_active(marker, marker_stat, checkpoint, checkpoint_stat):
    from moc_retail_phrasing import PhrasingModel
    from moc_retail_subcall import parent_for
    info = json.loads(marker.read_bytes())
    parent = {**parent_for(checkpoint), "clause_reader": source_digest(Path(__file__).with_name("moc_retail_phrasing.py"))}
    if info["parent"] != parent or any(
        source_digest(Path(__file__).with_name(name)) != digest
        for name, digest in info["readers"].items()
    ):
        raise ValueError("Retail checkpoint or reader differs from the validated version")
    return PhrasingModel.load(checkpoint), parent


def token(path):
    st = path.stat()
    return st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size


def handle(prompt,store,reference,run,stage,admission,native_control,on_event):
    out = C.c_void_p()
    ref_b = reference.isoformat().encode("utf-8") if hasattr(reference, "isoformat") else (
        str(reference).encode("utf-8") if reference else None
    )
    rc = _retail_lib().anpm_retail_live_serve(
        str(store.path).encode("utf-8"),
        prompt.encode("utf-8"),
        ref_b,
        b'{"error":"__DEFER_FALLBACK__"}',
        C.byref(out),
    )
    if rc == 0:
        return False
    if rc < 0:
        raise_retail(RuntimeError)
    res = take_json(out)
    result = res["context_trace"]
    run.update(variant="retail_context",skill="retail_offer_scope",bindings=res["bindings"] or {},
               graph={"primitives":{}},training_junctions=[],reason=res["reason"],context_trace=result)
    run.pop("artifact_sha256",None)
    for i,visit in enumerate(result.get("context_trace", [])):
        stage("retail_context_"+str(i),visit["context"],visit["status"],{"evidence":visit["detail"]})
    if res.get("accepted"):
        admission("hit","Retail scope supplied the price and rate","ok",contract=TARGET,execution_route="ANPM only")
        stage("context_call","Retail dendrite supplied the percentage inputs","ok",
              {"calls":result["calls"],"inputs":result["bindings"]})
        for node in result["node_trace"]:
            stage(node["name"],node["operation"],"ok",{**node,"candidate_only":False})
        run.update(accepted=True,route="moc",route_kind="anpm_only",execution_route="ANPM only",
                   answer=res["answer"],program=res["program"])
        stage("native","Inkling inference","skipped",{"execution":result["reason"]})
        stage("finish","Answer from the percentage pathway","ok",{"answer":run["answer"]})
    else:
        admission("miss","Retail context deferred to Inkling","miss",reason=res["reason"])
        start=perf_counter()
        try:
            teacher_prompt = fallback_prompt(prompt)
            raw=native_control(teacher_prompt,reference,default_zone=run["default_zone"],general_text=True,on_event=on_event,max_tokens=FALLBACK_TOKENS)
            finish = raw.get("finish_reason","unknown")
            visible = bool((raw.get("answer") or "").strip())
            exhausted = finish in ("limit","length","max_tokens")
            status = "empty" if not visible else "truncated" if exhausted else "complete"
            run.update(route="inkling",route_kind="fallback",execution_route="ANPM → Inkling fallback",
                       fallback_status=status,fallback_finish_reason=finish,fallback_token_budget=FALLBACK_TOKENS,
                       fallback_engine_timings=raw.get("engine_timings"),
                       fallback_teacher_prompt_sha256=sha256(teacher_prompt.encode()).hexdigest(),
                       ordinary_request_id=raw["id"],answer=raw["answer"],prompt_rows=raw["prompt_rows"],
                       decode_rows=raw["decode_rows"],ordinary_wall_ms=(perf_counter()-start)*1000)
            labels = {"complete":"Inkling answered after the scope check",
                      "truncated":"Inkling returned a truncated answer","empty":"Inkling returned no visible answer"}
            stage("native",labels[status],"executed" if status=="complete" else "incomplete",{
                "request_id":raw["id"],"output":raw["answer"],"prompt_rows":raw["prompt_rows"],
                "finish_reason":finish,"token_budget":FALLBACK_TOKENS,"response_status":status,
                "decode_rows":raw["decode_rows"],"qualifying_pathway":False})
        except (OSError,RuntimeError,ValueError) as exc:
            run.update(route="error",route_kind="error",execution_route="Inkling request failed",answer=None,
                       prompt_rows=None,decode_rows=None)
            stage("native","Inkling inference","error",{"error":str(exc)})
    return True


@lru_cache(maxsize=8)
def _pointer(path, stamp):
    return json.loads(path.read_bytes())
