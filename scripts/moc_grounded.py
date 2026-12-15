"""Bind bounded compound requests and execute a teacher-authored, typed numerical pathway."""
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
from fractions import Fraction
from html import escape
import json
from pathlib import Path
import re
import subprocess
from time import perf_counter_ns
from zoneinfo import ZoneInfo

from moc_grounded_compiler import OUTPUTS, propose
from moc_grounded_ops import GROUND_OPS, SCHEMA
from moc_grounded_vision import oven_readout, read_ocr, sketch_tabs, tuner_readouts
import moc_temperature

POLICY = "grounded-typed-v1"
QUANTITIES = "one two three four five six seven eight nine ten eleven twelve".split()
CITIES = {"seoul":"Asia/Seoul","tokyo":"Asia/Tokyo","london":"Europe/London",
          "new york":"America/New_York","los angeles":"America/Los_Angeles"}
OPERATION = {"retail":"priced_subtotal", "oven":"explain_dual_scale", "temperature":"worked_celsius_conversion",
             "museum":"build_tabbed_page", "calendar":"tomorrow_weekday_ticket", "radio":"log_signed_difference"}
GRAMMARS = {
    "retail": (r"(?:for a shopping comparison,?\s*)?(?:get|find|look up) the (?:latest|current) (?:quoted )?price for oats "
               r"and (?:calculate|give|work out) the subtotal for (?P<count>[a-z]+|[0-9]{1,4}) bags",),
    "oven": (r"(?:in the attached (?:picture|image),? )?read the oven (?:dial|display) and explain why "
             r"(?:it is marked in|it shows|there are) two (?:units|scales)",),
    "museum": (r"(?:turn|convert) the attached (?:museum|exhibit) sketch into an interactive web ?page and "
               r"(?:describe|explain) how the controls work",),
    "calendar": (r"(?:return|give) tomorrow['’]s weekday in (?P<city>[a-z ]+) and "
                 r"(?:create|make) an svg ticket (?:displaying|showing) it",),
    "radio": (r"from (?:a picture of|the attached image of) a radio panel,? read its two scales,? "
              r"subtract the displayed values and write a script that logs the difference",)
}


def bind(prompt):
    text = " ".join(prompt.split()).strip(".?!").casefold()
    t = moc_temperature.bind(prompt)
    if t and t["source_unit"] == "C" and t["target_unit"] == "F" and t["presentation"] == "worked":
        return {"domain":"temperature","prompt":prompt,"number":t["number"]}
    if t and t["source_unit"] == "F" and t["presentation"] == "worked":
        return {"domain":"temperature","source_unit":"F","prompt":prompt,"number":t["number"]}
    for domain, patterns in GRAMMARS.items():
        for pattern in patterns:
            m = re.fullmatch(pattern,text)
            if not m:
                continue
            b = {"domain":domain,"prompt":prompt}
            if domain == "retail":
                word = m["count"]
                count = QUANTITIES.index(word)+1 if word in QUANTITIES else int(word) if word.isdigit() else 0
                if not 1 <= count <= 9999:
                    return None
                b["count"] = count
            if domain == "calendar":
                zone = CITIES.get(m["city"])
                if not zone:
                    return None
                b["zone"] = zone
            return b
    return None


def contract(binding):
    domain = binding["domain"]
    if domain == "temperature" and binding.get("source_unit") == "F":
        return {"domain":domain,"operation":"worked_fahrenheit_conversion","format":"Reverse conversion","policy":POLICY}
    return {"domain":domain,"operation":OPERATION[domain],"format":OUTPUTS[domain],"policy":POLICY}


def validate(graph, target):
    if not isinstance(graph,dict) or graph.get("schema") != SCHEMA:
        raise ValueError("Missing compatible teacher graph")
    nodes = graph.get("nodes")
    if not isinstance(nodes,list) or not 1<=len(nodes)<=32 or type(graph.get("output")) is not int or graph["output"] != len(nodes)-1:
        raise ValueError("Invalid output index or graph size")
    used = set()
    signatures = set()
    for i,n in enumerate(nodes):
        if not isinstance(n,dict) or set(n) != {"op","inputs"} or n["op"] not in GROUND_OPS:
            raise ValueError("Instruction outside primitive vocabulary")
        op,refs = n["op"],n["inputs"]
        args,_ = GROUND_OPS[op]
        if not isinstance(refs,list) or len(refs) != len(args):
            raise ValueError(f"{op} needs {len(args)} ordered operands")
        for j,(ref,arg) in enumerate(zip(refs,args)):
            if type(ref) is not int or not 0<=ref<i or GROUND_OPS[nodes[ref]["op"]][1] != arg:
                raise ValueError(f"Invalid edge to node {i} ({op}) input {j}, expected {arg}")
            used.add(ref)
        key = op,tuple(refs)
        if key in signatures:
            raise ValueError("Duplicate instruction")
        signatures.add(key)
    if used != set(range(len(nodes)-1)) or GROUND_OPS[nodes[-1]["op"]][1] != target:
        raise ValueError("Unused nodes or incorrect output type")


def multiply_price(price, count):
    """Implementation of the grounded Price × Count → Subtotal opcode."""
    return price * count


def read_quote(quote):
    if not isinstance(quote,dict) or not all(isinstance(quote.get(k),str) and quote[k].strip() for k in
        ("merchant","product","currency","size","page","price","fetched_utc")):
        raise ValueError("Missing current retail quotation")
    if "oat" not in quote["product"].lower() or "bag" not in quote["size"].lower() or not quote["page"].startswith("https://"):
        raise ValueError("Quote does not identify bagged oats and a source")
    if not re.fullmatch(r"[A-Z]{3}",quote["currency"]) or not re.fullmatch(r"\d{1,7}(?:\.\d{1,2})?",quote["price"]):
        raise ValueError("Unrecognized currency or unit price")
    if datetime.fromisoformat(quote["fetched_utc"]).tzinfo is None:
        raise ValueError("Quote time must identify an instant")
    return quote


def tabs_html(spec):
    title,tabs = spec
    buttons,panels = [],[]
    for i,(label,h,body) in enumerate(tabs):
        buttons.append(f'<button type="button" aria-controls="panel-{i}" aria-pressed="{str(i==0).lower()}">{escape(label)}</button>')
        hidden = " hidden" if i else ""
        panels.append(f'<section id="panel-{i}" role="tabpanel"{hidden}><h2>{escape(h)}</h2><p>{escape(body)}</p></section>')
    script = """document.querySelectorAll('button').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    document.querySelectorAll('section').forEach(p => p.hidden = p.id !== button.getAttribute('aria-controls'));
  });
});"""
    content = (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{escape(title)}</title>'
               '<style>body{max-width:54rem;margin:3rem auto;padding:0 1rem;font:1.15rem system-ui}button{margin-right:.6rem;padding:.5rem 1rem}'
               '[aria-pressed=true]{background:#263d40;color:white}section{border:1px solid #aaa;margin:1rem 0;padding:1rem}</style>'
               f'<h1>{escape(title)}</h1><nav>{"".join(buttons)}</nav>{"".join(panels)}<script>{script}</script></html>')
    return fenced("Select a tab to show its exhibit and hide the previous panel.","html",content)


def fenced(text,lang,content):
    fence = chr(96)*3
    return f"{text}\n\n{fence}{lang}\n{content}\n{fence}"


def svg_ticket(zone,day):
    place = zone.split("/")[-1].replace("_"," ")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="440" height="180" viewBox="0 0 440 180" role="img" '
           f'aria-label="{escape(place)} weekday ticket"><rect x="6" y="6" width="428" height="168" rx="18" fill="#193c39"/>'
           f'<g fill="white" font-family="sans-serif"><text x="32" y="57" font-size="23">{escape(place)} · Tomorrow</text>'
           f'<text x="32" y="126" font-size="45">{escape(day)}</text></g></svg>')
    return fenced(f"Tomorrow in {place} is {day}.","svg",svg)


def render_logger(pair,delta):
    a,x,b,y = pair
    js = f"function logDifference(a, b) {{\n  console.log(a - b);\n}}\nlogDifference({x}, {y});"
    return fenced(f"Tuner {a}: {x} MHz. Tuner {b}: {y} MHz. Difference ({a} − {b}): {delta} MHz.","js",js)


def evaluate(graph,binding,evidence, *, output_node=None, timed=False):
    """Evaluate a stored graph or only the dependencies of an exported intermediate."""
    validate(graph,contract(binding)["format"])
    output = graph["output"] if output_node is None else output_node
    if type(output) is not int or not 0 <= output < len(graph["nodes"]):
        raise ValueError("Invalid intermediate export")
    needed = {output}
    for index in range(output, -1, -1):
        if index in needed:
            needed.update(graph["nodes"][index]["inputs"])
    def source_instant():
        instant = datetime.fromisoformat(str(evidence["instant"]))
        if instant.tzinfo is None:
            raise ValueError("A timezone-aware reference instant is required")
        return instant
    jobs = {
        "bag_count":lambda: binding["count"], "retail_quote":lambda: read_quote(evidence["quote"]),
        "unit_price":lambda q: Decimal(q["price"]), "multiply_price":multiply_price,
        "quote_receipt":lambda q,n,total: (f"{q['merchant']} · {q['size']} of {q['product']} at {q['currency']} {q['price']} per bag. "
                   f"{n} bags × {q['price']} = {q['currency']} {total:.2f} before tax and shipping. "
                   f"Source: {q['page']} (observed {q['fetched_utc']})."),
        "source_png":lambda:Path(evidence["image"]) if evidence["image"] else None, "read_ocr":read_ocr,
        "oven_readout":oven_readout, "equivalent_scales":lambda p:
            f"The oven is set to {p[0]} °C or {p[1]} °F. The two scales show the same temperature for recipes using either unit.",
        "source_celsius":lambda:Decimal(binding["number"]), "scale_nine_fifths":lambda c:c*9/5,
        "plus_32":lambda diff:diff+32,"worked_conversion":lambda c,f:f"{c} °C × 9/5 + 32 = {f} °F.",
        "source_fahrenheit":lambda:Fraction(binding["number"]), "minus_32":lambda f:f-32,
        "scale_five_ninths":lambda diff:diff*Fraction(5,9),
        "worked_reverse_conversion":lambda f,c:f"({moc_temperature.display(f)} °F − 32) × 5/9 = {moc_temperature.display(c)} °C.",
        "sketch_tabs":sketch_tabs,"render_tabs":tabs_html,"reference_instant":source_instant,"request_zone":lambda:binding["zone"],
        "local_date":lambda t,z:t.astimezone(ZoneInfo(z)).date(),"add_one_day":lambda d:d+timedelta(days=1),
        "weekday":lambda d:d.strftime("%A"),"svg_ticket":svg_ticket,"tuner_readouts":tuner_readouts,
        "first_operand":lambda p:p[1],"second_operand":lambda p:p[3],"subtract_mhz":lambda a,b:a-b,
        "render_logger":render_logger,
    }
    values,trace = [None]*len(graph["nodes"]),[]
    for i,n in enumerate(graph["nodes"]):
        if i not in needed:
            continue
        args = [values[x] for x in n["inputs"]]
        before = perf_counter_ns() if timed else 0
        result = jobs[n["op"]](*args)
        elapsed_us = (perf_counter_ns()-before)/1000 if timed else None
        values[i] = result
        if n["op"] == "read_ocr":
            shown = [l.text for l in result]
        elif i == graph["output"]:
            shown = result.split(chr(96)*3)[0].strip()[:320]
        elif isinstance(result,dict):
            shown = {k:result[k] for k in ["merchant","price","currency","size"]}
        else:
            shown = str(result)
        step = {"node":i,"op":n["op"],"inputs":n["inputs"],"output":shown}
        if timed:
            step["execution_us"] = elapsed_us
        trace.append(step)
    return {"answer":values[output],"nodes":trace,"contract":contract(binding)}, values


def normalized(txt):
    return " ".join(txt.replace("**","").replace("’","'").split()).casefold()


def number(text,n,unit):
    # Numeric boundaries exclude incidental digit substrings in prices and JavaScript.
    value = Decimal(str(n))
    p = r"(?<![\d.])([+-]?\d+(?:\.\d+)?)(?!\d)\s*"+unit
    return any(Decimal(match[1]) == value for match in re.finditer(p,text,re.I))


def agreement(binding,graph,evidence,teacher):
    """Check teacher observations against independent external evidence and numerical semantics."""
    candidate,values = evaluate(graph,binding,evidence)
    outs = {node["op"]:v for node,v in zip(graph["nodes"],values)}
    t = normalized(teacher)
    domain = binding["domain"]
    if domain=="retail":
        q = evidence["quote"]
        total = Decimal(q["price"])*binding["count"]
        ok = (number(t,total,"") and number(t,q["price"],"") and
              (normalized(q["merchant"]) in t or q["page"].casefold() in t))
    elif domain=="temperature" and binding.get("source_unit") == "F":
        f = Fraction(binding["number"])
        expected = moc_temperature.oracle("F",f)
        moc_temperature.check_teacher(teacher, {"source_unit":"F","target_unit":"C","number":binding["number"],
                                                "presentation":"worked"}, expected)
        ok = outs.get("source_fahrenheit")==f and outs.get("scale_five_ninths")==expected
    elif domain=="temperature":
        c = Decimal(binding["number"])
        # Two fixed physical calibration points give an independent affine oracle.
        expected = Decimal(32)+(Decimal(212)-32)*c/100
        ok = (number(t,expected,r"(?:°\s*)?(?:f\b|fahrenheit)") and
              outs.get("plus_32")==expected and bool(re.search(r"9\s*[/÷]\s*5|1\.8|frac\s*\{9\}\{5\}",t)))
    elif domain=="oven":
        c,f = outs["oven_readout"]
        ok = number(t,c,r"(?:°\s*)?(?:c\b|celsius)") and number(t,f,r"(?:°\s*)?(?:f\b|fahrenheit)")
    elif domain=="museum":
        title,tabs = outs["sketch_tabs"]
        ok = all(normalized(s) in t for s in [title,*(s for tab in tabs for s in tab)])
    elif domain=="calendar":
        day = (datetime.fromisoformat(evidence["instant"]).astimezone(ZoneInfo(binding["zone"])).date()+timedelta(days=1)).strftime("%A")
        ok = outs["weekday"]==day and day.casefold() in t
    else:
        _,a,_,b = outs["tuner_readouts"]
        t = t.split(chr(96)*3)[0]
        refs = next(n["inputs"] for n in graph["nodes"] if n["op"]=="subtract_mhz")
        types = [graph["nodes"][i]["op"] for i in refs]
        ok = (types==["first_operand","second_operand"] and outs["subtract_mhz"]==a-b and
              all(number(t,v,r"mhz\b") for v in [a,b,a-b]))
    if not ok:
        raise ValueError("Teacher answer and independently bound evidence or expression disagree")
    return candidate


EXPECTED_ERRORS = (ValueError,KeyError,TypeError,OSError,ArithmeticError,subprocess.SubprocessError)


def learn(store,binding,teacher_answer,*,verified,proposed_graph=None,validate_candidate=None,quote=None,instant=None,image=None):
    if not binding:
        return {"admitted":False,"reason":"Request outside a grounded contract"}
    c = contract(binding)
    if not verified:
        return {"admitted":False,"reason":"Teacher failed independent answer or artifact checks","contract":c}
    try:
        candidate = agreement(binding,proposed_graph,{"quote":quote,"instant":instant,"image":image},teacher_answer)
        if validate_candidate is not None and not validate_candidate(candidate):
            raise ValueError("Candidate execution failed the independent answer or artifact check")
        ops = [n["op"] for n in proposed_graph["nodes"]]
        provenance = {"source":"Inkling visible answer and teacher-proposed typed DAG",
                      "teacher_sha256":hashlib.sha256(teacher_answer.encode()).hexdigest(),
                      "validation":"typed wires, external grade, source binding and teacher agreement"}
        store.admit(c,ops,provenance,graph=proposed_graph)
        return {"admitted":True,"reason":"Verified answer and accepted teacher-proposed operand graph",
                "contract":c,"program":ops,"graph":proposed_graph}
    except EXPECTED_ERRORS as exc:
        return {"admitted":False,"reason":str(exc),"contract":c}


def try_serve(store,binding,*,quote=None,instant=None,image=None):
    if not binding:
        return None,"Request outside a grounded contract"
    try:
        saved = store.lookup_execution(contract(binding))
        if saved is None:
            return None,"No pathway admitted for this contract"
        result,_ = evaluate(saved["graph"],binding,{"quote":quote,"instant":instant,"image":image})
        return result,"Executed the admitted teacher-proposed graph with the current inputs"
    except EXPECTED_ERRORS as exc:
        return None,"Input or graph guard: "+str(exc)


def serve(store,binding,**inputs):
    return try_serve(store,binding,**inputs)[0]
