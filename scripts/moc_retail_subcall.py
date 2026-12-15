"""Execute a reviewed retail decision against an existing numerical percentage pathway."""
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from moc_context_links import contract_id, remember, resolve
from moc_percentage import contract
from moc_teacher_graph import POLICY, SCHEMA, execute


TARGET = {**contract({"operation": "remaining"}), "policy": POLICY, "graph_schema": SCHEMA}
ROLE = "discounted_price"
INPUT = "eligible_item_price,percent"
OUTPUT = "discounted_item_price"


def parent_for(checkpoint):
    return {"domain": "retail_offer_scope", "checkpoint_sha256": sha256(Path(checkpoint).read_bytes()).hexdigest()}


def prepare(store, parent):
    """Bind a reviewed scope checkpoint to a materialized numerical graph at study setup."""
    record = store.lookup(TARGET)
    if record is None or (record.get("graph") or {}).get("schema") != SCHEMA:
        return False
    remember(store.path, parent, ROLE, TARGET, INPUT, OUTPUT)
    return True


def reviewed_trial(prompt, model, store, parent):
    start = perf_counter_ns()
    route = model.predict(prompt)
    result = dict(served=False, answer=None, bindings=route.get("bindings"), reason=route["reason"],
                  relations=route.get("relations", []), signature=route.get("signature"),
                  applies=route.get("applies"), context_trace=route.get("trace", []), node_trace=[], calls=[])
    if route["serve"]:
        bindings = route["bindings"]
        record = store.lookup(TARGET) if (bindings["operation"] == "remaining" and bindings["unit"] in {"dollars", "euros"}
                 and resolve(store.path, parent, ROLE, TARGET, INPUT, OUTPUT)) else None
        if record is None or (record.get("graph") or {}).get("schema") != SCHEMA:
            result["reason"] = "The scope evidence qualified but the admitted price pathway or typed link is unavailable."
        else:
            target_id = contract_id(TARGET)
            def trace(name, fields):
                result["node_trace"].append(dict(name=name, node_id=f"{target_id}/{fields['node']}", **fields))
            result["answer"] = execute(record["graph"], bindings, trace)[0]
            result["served"] = True
            result["calls"].append(dict(parent=contract_id(parent), target=target_id, role=ROLE,
                                        input_type=INPUT, output_type=OUTPUT))
    result["elapsed_ms"] = (perf_counter_ns()-start)/1e6
    return result
