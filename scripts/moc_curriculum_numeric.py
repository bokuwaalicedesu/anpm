"""Dispatch intact curriculum examples to their typed teacher and numerical compiler."""
from moc_curriculum_teacher import teacher as request_teacher
from moc_money_composition import compile_job as compile_money
from moc_percentage import bind, contract
from moc_percentage_policy import PERCENT_POLICY
from moc_teacher_graph import POLICY, SCHEMA, compile_teacher


def teacher(example,endpoint=None):
    if example.get("domain")=="percentage_change":
        return request_teacher(example,endpoint,policy=PERCENT_POLICY.strip())
    return request_teacher(example,endpoint)


def compile_job(example,answer,store,background_call=None):
    if example.get("domain")!="percentage_change":
        return compile_money(example,answer,store,background_call)
    binding=bind(example["prompt"])
    if not binding or any(k in example and example[k]!=binding[k] for k in ("operation","base","rate","unit")):
        return {"status":"rejected","reason":"Could not verify the supplied percentage bindings"}
    context={**contract(binding),"policy":POLICY,"graph_schema":SCHEMA}
    try:
        graph,evidence=compile_teacher(answer,binding)
    except (ValueError,ArithmeticError) as exc:
        return {"status":"rejected","contract":context,"reason":str(exc)}
    old=store.lookup_execution(context)
    if old is None:
        store.admit(context,[n["op"] for n in graph["nodes"]],evidence,graph=graph)
    return {"status":"known" if old else "admitted","contract":context,"compiler_positions":0,
            "graph":old["graph"] if old else graph,"teacher_evidence":evidence}
