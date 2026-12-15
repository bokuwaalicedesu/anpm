"""Compose separately qualified integer economics, arithmetic and Python CLI components."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from itertools import permutations
import re

from moc_goods_ir import (ACTIONS, PORTS, action_names, check_actions, check_math, cli_lines,
                          compile_actions, compile_function, decode_integer, source_assignments, extract_actions, order_for_ports)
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
    low=prompt.casefold().strip()
    if not re.match(r"(?:teach|explain|learn|show)\b",low):
        return None
    if "def extend(" in low and re.search(r"\b(unit|quantity)\b",low):
        return "math"
    if "def levy(" in low and "basis points" in low and "tax-exclusive" in low:
        return "economics"
    if ("python" in low and "positional" in low and "command-line" in low
            and "nonnegative" in low and re.search(r"\b(procedure|skill|method)\b",low)):
        return "python"
    return None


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
    low=" ".join(prompt.casefold().split()).strip(" .?")
    if (not re.match(r"(build|make|create|write|generate|produce|design)\b",low)
            or not re.search(r"\bpython\b",low) or not re.search(r"\b(cli|command.line)\b",low)
            or not re.search(r"\b(tax|levy)\b",low)):
        return None, None
    fail=lambda reason:(None,reason)
    if re.search(r"\b(included|inclusive|exempt\w*|voucher|discount|multiple|separate|each individual|jurisdiction|actual|today|current|threshold|band|refund|gui|web|per.item|per.piece|banker\w*)\b",low):
        return fail("This request specifies a tax, application, or rounding policy outside the learned contract.")
    # Consume every clause. Unrecognized additions must not quietly alter the requested policy.
    pieces=[s.strip() for s in re.split(r"(?<=[a-z])\.\s+",low)]
    opening=re.fullmatch(r"(?:build|make|create|write|generate|produce|design) (?:a |an )?python (?:cli(?: app)?|command.line (?:app|tool|program)) for ([a-z]+(?: [a-z]+){0,2}) sales(?: with (.+))?",pieces[0])
    if opening is None:
        return fail("Could not bind the goods application and price convention.")
    good, policy=opening.groups()
    rate=None
    if policy:
        fixed=re.fullmatch(r"(?:a |an )?(?:fictional |made.up |hypothetical )?(\d{1,3}(?:\.\d{1,2})?)% (?:add.on (?:sales )?tax|tax on the (?:pre.tax|tax.exclusive) price)",policy)
        if not fixed:
            return fail("Provide a fictional tax-exclusive rate or request a rate input.")
        rate=int(Decimal(fixed[1])*100)
        if rate>10000:
            return fail("This rate exceeds the verified component range of 10,000 basis points.")
    out=None; has_inputs=False; has_rounding=False; exclusive=bool(policy)
    for clause in pieces[1:]:
        if re.fullmatch(r"(?:prices|unit prices) (?:exclude tax|are tax.exclusive)",clause):
            exclusive=True
        elif re.fullmatch(r"(?:round (?:the )?(?:line )?tax (?:once )?(?:on the line )?(?:to the nearest cent,? half up|half.up to cents)|use half.up cent rounding on the line)",clause):
            has_rounding=True
        elif re.fullmatch(r"(?:the user enters|take|accept|read) (?:a )?unit price in cents (?:and (?:a )?quantity)",clause):
            if has_inputs or rate is None: return fail("Conflicting or missing rate input declaration.")
            has_inputs=True
        elif re.fullmatch(r"(?:the user enters|take|accept|read) (?:a )?unit price in cents, (?:a )?quantity,? and (?:a )?(?:user.supplied )?(?:tax )?rate in basis points",clause):
            if has_inputs or rate is not None: return fail("The requested rate is both fixed and user-supplied.")
            has_inputs=True
        else:
            output=re.fullmatch(r"(?:show|output|print|display) ((?:subtotal|tax|total)(?:(?:,? (?:then |and )?|,)(?:subtotal|tax|total)){0,2})(?:,? in that order)?",clause)
            if output and not out:
                out=tuple(re.findall(r"\b(subtotal|tax|total)\b",output[1]))
                if len(set(out))!=len(out): return fail("Repeated output role.")
            else:
                return fail("An instruction in the application specification could not be bound.")
    if not (has_inputs and has_rounding and exclusive and out and set(out)&{"tax","total"}):
        return fail("Specify inputs, a tax-exclusive rate, half-up line rounding, and the requested outputs.")
    return Spec(good,rate,out),None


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
    """Demand-driven linking from output ports. The caller's declarations supply input ports."""
    ordered=order_for_ports(spec.outputs,{"price","quantity","rate"},PORTS)
    links=[]
    for kind in ordered:
        if kind not in available:
            raise ValueError("Missing verified component: "+kind)
    if "python" not in available: raise ValueError("Missing verified component: python")
    fields=("unit_price_cents","quantity") + (("rate_bps",) if spec.rate is None else ())
    src=["#!/usr/bin/env python3",f'"""Receipt for {spec.good} sales. Amounts are integer cents. Verified rates span 0 to 10,000 basis points."""',
         "import sys","",f"fields = {fields!r}",f"labels = {spec.outputs!r}","",
         "def calculate("+", ".join(fields)+"):", "    price = unit_price_cents",
         "    rate = "+("rate_bps" if spec.rate is None else str(spec.rate))]
    if spec.rate is None:
        src.extend(["    if rate > 10000:", "        sys.exit('rate exceeds verified range of 10000 basis points')"])
    producers=dict(price="input:unit_price_cents",quantity="input:quantity",
                   rate="input:rate_bps" if spec.rate is None else "spec:fixed_rate")
    for kind in ordered:
        ports,outputs=PORTS[kind]
        code,_=available[kind]
        for name in ports: links.append(dict(source=producers[name],port=name,target=identifier(kind)))
        for name,value in source_assignments(code,ports,outputs):
            src.append("    "+name+" = "+value)
        for name in outputs:
            producers[name]=identifier(kind)
    src.append("    return ("+", ".join(spec.outputs)+",)")
    src.extend(["","if __name__ == '__main__':",*("    "+line for line in cli_lines(available["python"][0]))])
    links += [dict(source=producers[name],port=name,target=identifier("python")) for name in spec.outputs]
    return "\n".join(src)+"\n",[available[k][1] for k in [*ordered,"python"]],links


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
