"""Compose separately qualified integer economics, arithmetic and Python CLI components (C++20 libanpm_retail.so)."""
import ctypes as C
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from itertools import permutations
import re

from moc_goods_ir import (ACTIONS, PORTS, action_names, check_actions, check_math, cli_lines,
                          compile_actions, compile_function, decode_integer, source_assignments, extract_actions, order_for_ports)
from moc_native_retail import lib as _retail_lib, raise_retail, take_json, take_optional_string, take_string, to_json_bytes
from moc_ram import encode
from moc_router_unanswered import completion_issue
from moc_teaching_loop import claim_status, record_trial


def context(kind):
    return dict(domain={"math":"basic_math","economics":"basic_economics","python":"python_coding"}[kind],
                operation={"math":"extend_units","economics":"exclusive_transaction_levy","python":"positional_integer_cli"}[kind],
                policy="typed-component-v1")


def identifier(kind):
    return sha256(encode(context(kind))).hexdigest()


def subject(prompt):
    out = C.c_void_p()
    rc = _retail_lib().anpm_goods_subject(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_retail(ValueError)
    return take_string(out) if rc == 1 else None


@dataclass(frozen=True)
class Spec:
    good: str
    rate: int | None
    outputs: tuple[str, ...]

    def __post_init__(self):
        if not isinstance(self.good,str) or not re.fullmatch(r"[a-z]+(?: [a-z]+){0,2}",self.good):
            raise ValueError("Invalid product label")
        if self.rate is not None and (type(self.rate) is not int or not 0<=self.rate<=10000):
            raise ValueError("Rate outside the verified interval")
        if (not self.outputs or not set(self.outputs)<=set(PORTS["math"][1]+PORTS["economics"][1])
                or len(self.outputs)!=len(set(self.outputs))):
            raise ValueError("Invalid or duplicated output port")


def bind(prompt):
    spec_out = C.c_void_p()
    reason_out = C.c_void_p()
    rc = _retail_lib().anpm_goods_bind(prompt.encode("utf-8"), C.byref(spec_out), C.byref(reason_out))
    if rc < 0:
        raise_retail(ValueError)
    if rc == 1:
        data = take_json(spec_out)
        return Spec(data["good"], data["rate"], tuple(data["outputs"])), None
    return None, take_optional_string(reason_out)


def _load(store, kind):
    key=identifier(kind)
    record=store.lookup_execution_id(key)
    if not record: return None
    program=record["program"]
    if not isinstance(program,list) or len(program)!=2:
        raise ValueError("Invalid component checkpoint")
    source,code=program
    status=claim_status(store,"goods_app_component",key,source)
    if not status["active"]: return None
    blob=bytes.fromhex(code)
    receipt=dict(root=kind,graph_id=key,claim_id=status["claim_id"],source_id=source)
    if kind in PORTS:
        ir=decode_integer(blob,len(PORTS[kind][1]))
        receipt["arithmetic_sharing"]=dict(code_bytes=len(blob),operations=ir.operations,references=ir.references)
    return blob,receipt


def link(spec, available):
    """Demand-driven linking from output ports via C++20 libanpm_retail.so."""
    spec_obj = {"good": spec.good, "rate": spec.rate, "outputs": list(spec.outputs)}
    avail_obj = {k: {"code_hex": v[0].hex(), "receipt": v[1]} for k, v in available.items()}
    out = C.c_void_p()
    rc = _retail_lib().anpm_goods_link(to_json_bytes(spec_obj), to_json_bytes(avail_obj), C.byref(out))
    if rc != 1:
        raise_retail(ValueError)
    data = take_json(out)
    return data["code"], data["roots"], data["links"]


def _ordinary(prompt, call, reference, budget, on_event, run):
    from path_native_client import continue_visible_answer
    with continue_visible_answer(prompt,"\n"):
        reply=call(prompt,reference,general_text=True,max_tokens=budget,on_event=on_event)
    run.update(native=reply,answer=reply["answer"],route=reply["route"],prompt_rows=reply["prompt_rows"],
               decode_rows=reply["decode_rows"])
    return reply


def _project_cli(reply, call, reference, budget):
    from path_native_client import continue_visible_answer
    # Tokens are presented alphabetically. The student receives no canonical sequence.
    query=("Translate the teacher's CLI algorithm into a single space-separated sequence of instructions. "
           "APPLY calls the supplied function, ARGS retrieves raw arguments, ARITY checks the declared argument "
           "count, LABEL prints named outputs in order, NATURAL verifies the domain of parsed values, "
           "and PARSE converts fields into integers. Return only instructions in execution order. "
           "Use UNKNOWN if this algorithm does not support those behaviors.\nTeacher answer:\n"+reply["answer"])
    # All permutations of the four interior instructions can be proposed. Verification
    # independently checks whether their data dependencies and failure semantics hold.
    choices = ["ARGS " + " ".join(order) + " LABEL"
               for order in permutations(sorted(set(ACTIONS) - {"ARGS", "LABEL"}))]
    with continue_visible_answer(query,"\n"):
        projected=call(query,reference,general_text=True,max_tokens=min(320,budget or 320),answer_choices=[*choices,"UNKNOWN"])
    if issue:=completion_issue(projected):
        raise ValueError("CLI projection: "+issue)
    if projected.get("teacher_provider")!=reply.get("teacher_provider"):
        raise ValueError("The connected teacher changed while projecting the CLI")
    return compile_actions(projected["answer"]),projected


def handle(prompt, store, reference, run, stage, admission, call, budget, on_event=None):
    kind=subject(prompt)
    spec,reason=bind(prompt) if kind is None else (None,None)
    if not kind and spec is None and reason is None: return False
    trace=dict(roots=[],links=[])
    run.update(variant="goods_app",skill="goods_app",goods_app=trace,graph={"primitives":{}},training_junctions=[])
    stage("goods_bind","Bind the component lesson or application specification","ok" if kind or spec else "abstain",
          {"kind":kind,"spec":spec.__dict__ if spec else None,"reason":reason})
    try:
        if kind:
            existing=_load(store,kind)
            if existing:
                trace["roots"]=[existing[1]]
                run.update(route="moc",route_kind="anpm_only",execution_route="ANPM only",accepted=True,
                           answer=f"The verified {kind} component is available.",program=[kind])
                admission("hit","Component already qualified","ok",**trace)
                return True
            reply=_ordinary(prompt,call,reference,budget,on_event,run)
            if issue:=completion_issue(reply): raise ValueError(issue)
            if kind=="python":
                try:
                    code=extract_actions(reply["answer"])
                    projection=dict(request_id=reply["id"],source="ordered steps in visible teacher answer",
                                    actions=action_names(code))
                except ValueError:
                    code,probe=_project_cli(reply,call,reference,budget)
                    run["qualification"]=dict(teacher_calls=1,prompt_positions=probe["prompt_rows"],
                                              decode_positions=probe["decode_rows"])
                    projection=dict(request_id=probe["id"],answer=probe["answer"])
                checks=check_actions(code)
            else:
                code=compile_function(kind,reply["answer"])
                checks=check_math(kind,code)
                projection=None
            graph_id=identifier(kind); source=sha256((reply["id"]+"\0"+reply["answer"]).encode()).hexdigest()
            proof=dict(teacher_provider=reply.get("teacher_provider"),candidate_hex=code.hex(),projection=projection,
                       teacher_answer=reply["answer"],positive_and_boundary=checks)
            approved=record_trial(store,domain="goods_app_component",relation=graph_id,source_id=source,
                                  teacher_id=reply["id"],checks=checks,evidence=proof)
            if not approved["active"]: raise ValueError("Component failed an independent target or boundary check")
            store.admit(context(kind),[source,code.hex()],dict(teacher_request_id=reply["id"],claim_id=approved["claim_id"]))
            trace["roots"]=[_load(store,kind)[1]]
            stage("goods_verify","Check the executable component and its boundaries","ok",checks)
            admission("admitted","Commit the verified component","ok",component=kind,**trace)
            return True
        if spec:
            available={k:v for k in (*PORTS,"python") if (v:=_load(store,k))}
            try:
                code,roots,links=link(spec,available)
            except ValueError as exc:
                reason=str(exc)
            else:
                trace.update(roots=roots,links=links,source=code,filename=spec.good.replace(" ","-")+"-receipt.py",
                             cli_actions=action_names(available["python"][0]))
                for root in roots: stage("goods_"+root["root"],"Use "+root["root"]+" component","executed",root)
                stage("goods_link","Connect typed outputs to the requested app","executed",{"links":links,"outputs":spec.outputs})
                run.update(route="moc",route_kind="anpm_only",execution_route="ANPM only",accepted=True,
                           answer="\x60\x60\x60python\n"+code+"\x60\x60\x60",program=[r["root"] for r in roots])
                admission("hit","Compose the requested Python app","ok",component_count=len(roots))
                return True
        trace["reason"]=reason
        admission("rejected","Defer the unsupported application","abstain",reason=reason)
        _ordinary(prompt,call,reference,budget,on_event,run)
    except (ValueError,OSError,RuntimeError) as exc:
        admission("rejected","Component could not qualify","abstain",reason=str(exc))
        run["reason"]=str(exc)
        if run.get("answer") is None: run["route"]="error"
    return True
