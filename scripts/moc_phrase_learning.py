"""Learn a bounded current-reading comparison from the ordinary fallback and fresh Inkling trials."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import os
from random import Random
import re
from time import perf_counter

import moc_next_concept as comparison
import moc_oven_composition as oven

# Eligibility describes the syntax of one comparison slot. It does not assign its direction
# or its equality behavior. Scope-changing words and uncertain modifiers need separate frames.
DIRECTION = r"(?:above|below|over|under|beneath|beyond)"
ADJECTIVE = r"(?:higher|lower|less|greater|more|hotter|colder|warmer|cooler) than"
VERB = r"(?:exceed|surpass|top|outstrip)"
CUE_SHAPE = re.compile(
    rf"(?:(?:is|reads|measures|registers|lies|sits|stands|falls|comes in) "
    rf"(?:(?:not |strictly )?(?:{DIRECTION}|{ADJECTIVE})(?: or equal to)?|"
    rf"at (?:least|most)|no (?:{ADJECTIVE})|at or (?:{DIRECTION}))|"
    rf"(?:exceeds|surpasses|tops|outstrips)|does not (?:{VERB})|"
    rf"meets or (?:exceeds|surpasses))", re.ASCII)
TRUTH = {"001":"GT", "100":"LT", "011":"GE", "110":"LE"}
SYSTEM = ("Judge a conditional on the current displayed oven reading. Each listed case is independent. "
          "Use the exact wording given. Reply with a JSON array of three integers in row order, "
          "1 if the condition is true and 0 if false. If a single current reading cannot determine "
          "the condition or its boundary is vague, reply with X. Output only the array or X.")


def enabled():
    return os.environ.get("ANPM_PHRASE_LEARNING", "on").casefold() not in ("off","0","false","no")


def candidate(prompt):
    binding, cue, error = comparison.comparison_frame(prompt)
    if error or not CUE_SHAPE.fullmatch(cue) or binding["yes"] == binding["no"]:
        return None
    # Every subject accepted by this frame resolves to the single oven setting; no second
    # entity is allowed. Retain every word of the predicate, including logical negation.
    context = f"oven-oats-conditional.v1/current-oven-reading.{binding['unit']}/threshold.{binding['unit']}/USD-per-bag/boolean.v1"
    return binding, cue, context


def lookup(prompt, store, run, stage):
    """Offer exactly one learned comparison to the ordinary typed plan."""
    if not enabled():
        return None
    frame = candidate(prompt)
    if not frame:
        return None
    from moc_phrase_memory import lookup as stored, resume
    binding, cue, context = frame
    trace = run["phrase_learning"] = {"context_key":context, "cue":cue, "status":"unseen"}
    try:
        label = stored(store.path, context, cue)
        if label is None:
            resume(store.path, qualify)
    except (OSError, ValueError, RuntimeError) as error:
        trace.update(status="deferred",reason=str(error))
        stage("phrase_learning","Read learned comparison","deferred",trace.copy())
        return None
    if label in comparison.COMPARISON:
        binding["comparison"] = comparison.COMPARISON[label]
        trace.update(status="hit", label=label, reason="Same complete predicate and grounded comparison frame")
        stage("phrase_learning", "Use learned comparison", "hit", trace.copy())
        return "conditional", binding
    return None


def grounded_observation(store, binding, lines):
    """Use the actual fallback's OCR once and require the same typed execution roots."""
    import moc_conditional_plan as planner
    import moc_grounded as grounded
    if not lines:
        raise ValueError("No observed oven reading")
    record = store.lookup_execution(oven.OVEN)
    if not record or not record.get("graph"):
        raise ValueError("Missing admitted oven pathway")
    graph = record["graph"]
    grounded.validate(graph,oven.OVEN["format"])
    if graph["nodes"][oven.unique_op(graph,"oven_readout")]["inputs"] != [oven.unique_op(graph,"read_ocr")]:
        raise ValueError("Oven pathway lacks its qualified OCR export")
    readings = oven.displayed(lines)
    unit = binding["unit"]
    if set(readings) == {unit}:
        result = Fraction(readings[unit])
    else:
        from moc_context_links import matching_targets, resolve
        source = oven.OTHER[unit]
        parent, role, child, input_type, output_type = oven.reference(source)
        endpoints = matching_targets(store.path,parent,role,input_type,output_type)
        if len(endpoints) != 1 or not resolve(store.path,parent,role,child,input_type,output_type):
            raise ValueError("No unique qualified temperature conversion for the observed source unit")
        child_graph = store.lookup_execution(child)
        if not child_graph:
            raise ValueError("Missing admitted conversion")
        oven.ports(graph, child_graph["graph"], source)
        if source not in readings:
            raise ValueError("Missing source reading")
        value = Fraction(readings[source])
        result = (value*9/5+32) if source=="C" else (value-32)*5/9
        if unit in readings and Fraction(readings[unit]) != result:
            raise ValueError("Printed temperatures disagree")
    planner.resolve_port(store, {"directory_lookups":0,"dendrite_hits":0})
    return result


NUM = r"[+-]?[0-9]+(?:\.[0-9]+)?"
MONEY = rf"(?:USD\s*|\$\s*)({NUM})"
ANNOTATION = re.compile(
    rf"({NUM})(?:\s*°?\s*([FC]))?\s+(?:is |does )?(not )?"
    rf"(above|below|exceeds?|at/above|at/below|greater than|less than|at most|at least|"
    rf"higher than|lower than|hotter than|colder than)(?:\s+)({NUM})(?:\s*°?\s*([FC]))?", re.I)


GATE = re.compile(r'Gate check:\s*one setting \("SET TEMPERATURE"\) and one unit \("([FC])"\)'
                  r'\s*[-–—]\s*identified\.?', re.I | re.ASCII)


def annotation_true(text, measured, threshold, unit):
    """Check the teacher's explicit explanatory comparison against the original operands."""
    import moc_conditional_plan as planner
    check = ANNOTATION.fullmatch(text)
    if not check or Fraction(check[1]) != measured or Fraction(check[5]) != threshold:
        return False
    if any(u and u.upper()!=unit for u in (check[2],check[6])):
        return False
    word = {"exceed":"above","exceeds":"above","at/above":"at least","at/below":"at most",
            "hotter than":"above","colder than":"below"}.get(check[4].lower(),check[4].lower())
    return bool(planner.COMPARISONS[word](measured,threshold)) != bool(check[3])


def branch_witness(answer, binding, measured, observed_units=()):
    """A complete, uncontradicted set of visible fields independently witnesses one branch."""
    if not isinstance(answer,str) or len(answer)>1200:
        return None
    text = answer.replace("**","").strip()
    unit = binding["unit"]
    threshold = Fraction(binding["threshold"])
    lines = [line.strip().removeprefix("- ").strip() for line in text.splitlines() if line.strip()]
    if len(lines)==4:
        gate = GATE.fullmatch(lines[1].replace("“",'"').replace("”",'"'))
        if not gate or gate[1].upper()!=unit or set(observed_units)!={unit}:
            return None
        lines.pop(1)
    if len(lines)==3:
        t = re.fullmatch(rf"(?:oven )?(?:temperature|reading|setting)\s*[:=]\s*({NUM})\s*°?\s*{unit}\.?",lines[0],re.I)
        since = re.fullmatch(r"Since ([^,]+),\s*(bag count.*)",lines[1],re.I)
        if since and not annotation_true(since[1],measured,threshold,unit):
            return None
        n = re.fullmatch(r"bag count\s*[:=]\s*(\d+)(?: bags?(?: of oats)?)?(?:\s*\(([^()]*)\))?\.?",
                         since[2] if since else lines[1],re.I)
        cost = re.fullmatch(rf"subtotal(?: before tax)?\s*[:=]\s*(?:(\d+)\s*[x×*]\s*{MONEY}\s*=\s*)?{MONEY}\.?",lines[2],re.I)
        if not (t and n and cost):
            return None
        count = int(n[1])
        if cost[1] is not None and (int(cost[1])!=count or Decimal(cost[2])!=Decimal(binding["price"])):
            return None
        if n[2] is not None and not annotation_true(n[2],measured,threshold,unit):
            return None
        temperature,total = Fraction(t[1]),Decimal(cost[3])
    else:
        simple = re.fullmatch(rf"({NUM})\s*°\s*{unit},\s*(\d+) bags?(?: of oats)?,\s*{MONEY}(?: before tax)?\.?",text,re.I)
        if not simple:
            return None
        temperature,count,total = Fraction(simple[1]),int(simple[2]),Decimal(simple[3])
    if temperature!=measured or count not in (binding["yes"],binding["no"]) or total!=count*Decimal(binding["price"]):
        return None
    return {"reading":str(measured),"threshold":str(threshold),"selected_count":count,
            "branch":count==binding["yes"],"subtotal":str(total)}


def observe_fallback(store, run, lines, stage):
    """Enqueue only after the original unconstrained teacher has returned its visible answer."""
    from moc_phrase_memory import enqueue
    trace = run.get("phrase_learning",{})
    if trace.get("status") != "unseen":
        return
    frame = candidate(run["prompt"])
    if not frame:
        return
    binding, cue, context = frame
    native = run.get("native", {})
    start = perf_counter()
    try:
        if (native.get("route") != "inkling" or native.get("finish_reason") != "eos"
                or not isinstance(native.get("id"),str) or not native["id"]
                or not all(type(native.get(k)) is int and native[k]>0 for k in ("prompt_rows","decode_rows"))):
            raise ValueError("A complete measured Inkling fallback is required")
        measured = grounded_observation(store,binding,lines)
        observed_units = sorted(oven.displayed(lines))
        proof = branch_witness(native.get("answer"),binding,measured,observed_units)
        if proof is None:
            raise ValueError("The full visible temperature, selected count and subtotal could not be verified")
        ordinary = {k:native[k] for k in ("id","answer","finish_reason","prompt_rows","decode_rows")}
        ordinary.update(wall_ms=run["ordinary_wall_ms"],branch_witness=proof,observed_units=observed_units)
        observation = {"prompt":run["prompt"],"request_id":run["id"],"binding":binding,"cue":cue,
                       "context_key":context,"ordinary":ordinary}
        result = enqueue(store.path,context,cue,observation,qualify)
        trace.update(**result,reason="Fallback answer verified against the observed setting, quantity and subtotal")
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,ArithmeticError) as error:
        trace.update(status="deferred",reason=str(error))
    trace["observation_ms"] = (perf_counter()-start)*1000
    stage("phrase_learning","Learn comparison from this fallback",trace["status"],trace.copy())


def probe_rows(observation):
    """Change both thresholds and permute the position of every boundary outcome."""
    b = observation["binding"]
    seed = int.from_bytes(sha256(observation["prompt"].encode()).digest()[:8],"big")
    random = Random(seed)
    thresholds = random.sample([v for v in range(51,450) if v != Fraction(b["threshold"])],2)
    order = [-1,0,1]
    random.shuffle(order)
    for trial, threshold in enumerate(thresholds):
        rows = []
        for offset in order:
            reading = threshold+offset*random.randint(2,27)
            rows.append({"reading":reading,"threshold":threshold,"unit":b["unit"]})
        yield rows
        order = order[1:]+order[:1]


def ask_probe(prompt):
    from moc_phrase_memory import current_worker_guard
    from moc_phrase_probe import ask_control
    return ask_control(prompt,SYSTEM,guard=current_worker_guard())


def parse_probe(output, rows):
    """Consume the whole answer. In particular, JSON true/false are not literal integer labels."""
    try:
        bits = json.loads(output)
    except (ValueError,TypeError):
        return None
    if not isinstance(bits,list) or len(bits)!=3 or any(type(b) is not int or b not in (0,1) for b in bits):
        return None
    ordered = sorted(zip(rows,bits),key=lambda pair:pair[0]["reading"])
    return TRUTH.get("".join(str(bit) for _,bit in ordered))


def qualify(observation):
    from moc_ram_guard import require_headroom
    import moc_conditional_plan as planner
    start = perf_counter()
    ordinary = observation["ordinary"]
    b, cue = observation["binding"],observation["cue"]
    probes = []
    def decision(label,reason):
        positions = sum(r["prompt_rows"]+r["decode_rows"] for r in probes)
        return {"label":label,"reason":reason,"ordinary":ordinary,"probes":probes,
                "qualification_ms":(perf_counter()-start)*1000,"probe_positions":positions,
                "teacher_positions":positions+ordinary["prompt_rows"]+ordinary["decode_rows"]}
    # A queue restart reads a disk receipt. Re-bind its original observation before acquiring.
    frame = candidate(observation["prompt"])
    if not frame or frame != (b,cue,observation["context_key"]):
        return decision(None,"The recorded frame or complete cue did not rebind")
    proof = ordinary["branch_witness"]
    if proof != branch_witness(ordinary["answer"],b,Fraction(proof["reading"]),ordinary.get("observed_units",())):
        return decision(None,"The original visible answer no longer passes the observation check")
    labels = []
    for rows in probe_rows(observation):
        prompt = "\n".join(f"{i}. The current oven reading is {r['reading']} °{r['unit']}. "
                           f"Evaluate: the reading {cue} {r['threshold']} °{r['unit']}."
                           for i,r in enumerate(rows,1))
        require_headroom()
        before = perf_counter()
        native = ask_probe(prompt)
        require_headroom()
        receipt = {k:native[k] for k in ("id","finish_reason","answer","prompt_rows","decode_rows")}
        receipt.update(rows=rows,prompt=prompt,wall_ms=(perf_counter()-before)*1000)
        probes.append(receipt)
        if (native.get("route") != "inkling" or receipt["finish_reason"] != "eos"
                or not all(type(receipt[k]) is int and receipt[k]>0 for k in ("prompt_rows","decode_rows"))):
            raise RuntimeError("Inkling did not return a complete measured boundary trial; retry qualification")
        label = parse_probe(receipt["answer"],rows)
        if not label:
            return decision(None,"Teacher abstained or failed to return a single supported truth table")
        labels.append(label)
    if len(set(labels))!=1:
        return decision(None,"Teacher disagreed across changed thresholds")
    label = labels[0]
    operator = planner.COMPARISONS[comparison.COMPARISON[label]]
    if operator(Fraction(proof["reading"]),Fraction(proof["threshold"])) != proof["branch"]:
        return decision(None,"Boundary trials contradict the branch selected in the original answer")
    return decision(label,"Both independent threshold tables and the original grounded branch agree")
