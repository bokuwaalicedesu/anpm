"""Compose exported OCR lines from the admitted oven root with a typed temperature graph."""
from decimal import Decimal
from fractions import Fraction
import re

from moc_context_links import contract_id, matching_targets, resolve
import moc_grounded as grounded
from moc_grounded_vision import unique
from moc_temperature import display

UNIT = r"(?:degrees?\s+|°\s*)?(?:fahrenheit|celsius|[cf])"
TARGET = rf"(?P<unit>{UNIT})"
QUESTIONS = tuple(re.compile(pattern, re.I | re.ASCII) for pattern in (
    rf"(?:what is|what's) the oven(?:'s)? (?:setting|set temperature|temperature) in {TARGET}",
    rf"how hot is the oven in {TARGET}",
    rf"(?:please )?convert the oven(?:'s)? (?:setting|set temperature|temperature) (?:to|into) {TARGET}",
    rf"read the oven (?:display|dial|setting) and (?:give|report|express) (?:its|the) (?:temperature|setting) in {TARGET}",
))
DIGITAL = re.compile(r"([+-]?[0-9]{1,5}(?:\.[0-9]{1,4})?)\s*°?\s*([CF])", re.I | re.ASCII)
TYPE = {"C":"Celsius","F":"Fahrenheit"}
OTHER = {"C":"F","F":"C"}
OVEN = grounded.contract({"domain":"oven"})


def bind(prompt):
    text = " ".join(prompt.strip().split()).rstrip(".?!").replace("’","'")
    for pattern in QUESTIONS:
        match = pattern.fullmatch(text)
        if match:
            unit = re.sub(r"^(?:degrees?\s+|°\s*)", "", match["unit"], flags=re.I)
            return unit[0].upper()
    return None



def reference(source):
    target = OTHER[source]
    child = grounded.contract({"domain":"temperature", "source_unit":source})
    return OVEN, "convert_oven_" + source + "_to_" + target, child, TYPE[source], TYPE[target]


def displayed(lines):
    if not any(re.search(r"\bOVEN\b", line.text, re.I) for line in lines):
        raise ValueError("No oven label in the attachment")
    header = unique([line for line in lines if line.text.casefold() == "set temperature"], "SET TEMPERATURE caption")
    values = {}
    for line in lines:
        if line.top < header.bottom or not header.left <= line.middle <= header.right:
            continue
        match = DIGITAL.fullmatch(line.text)
        if not match:
            raise ValueError("Unrecognized value or unit under SET TEMPERATURE")
        unit = match[2].upper()
        if unit in values:
            raise ValueError("Multiple settings printed in the same unit")
        values[unit] = match[1]
    if not values:
        raise ValueError("No labelled digital temperature was readable")
    return values


def unique_op(graph, name):
    return unique([i for i,n in enumerate(graph["nodes"]) if n["op"] == name], name + " node")


def ports(oven, temperature, source):
    """Return actual local node indices for the persisted exporter and operand receiver."""
    ocr = unique_op(oven, "read_ocr")
    reading = unique_op(oven, "oven_readout")
    if oven["nodes"][reading]["inputs"] != [ocr]:
        raise ValueError("Oven readout does not consume the stored OCR export")
    start = unique_op(temperature, "source_celsius" if source == "C" else "source_fahrenheit")
    out_node = temperature["nodes"][temperature["output"]]
    required_render = "worked_conversion" if source == "C" else "worked_reverse_conversion"
    if out_node["op"] != required_render or out_node["inputs"][0] != start:
        raise ValueError("Temperature graph exports incompatible input or output")
    return ocr, start


def extend(trace, contract, result):
    key = contract_id(contract)
    for n in result["nodes"]:
        index = n["node"]
        ident = f"{key}/{index}"
        inputs = [f"{key}/{j}" for j in n["inputs"]]
        trace["nodes"].append({"id":ident,"contract_id":key,"local_index":index,
                               "op":n["op"],"inputs":inputs,"value":n["output"],"execution_us":n["execution_us"]})
        for ref in inputs:
            trace["edges"].append({"from":ref,"to":ident,"type":"operand"})


def compose(store, image, target, *, qualification=False, allow_direct=False):
    """Qualification can inspect a candidate without modifying the store or serving a user."""
    source = OTHER[target]
    parent, role, child, input_type, output_type = reference(source)
    trace = {"pathways":[],"nodes":[],"edges":[],
             "bindings":{"source_unit":source,"target_unit":target}, "candidate_only":qualification,
             "link":{"role":role,"registered":None,"used":False,"accepted":False}}
    observed = None
    try:
        if image is None:
            raise ValueError("The oven setting requires an attached PNG")
        pixels = None
        if allow_direct:
            # A request-local planner can consume an unambiguous reading already in
            # the requested unit. Keep the historical conversion route unchanged.
            entry = store.lookup_execution(parent)
            if not entry or not entry.get("graph"):
                raise ValueError("Missing admitted pathway: " + parent["operation"])
            graph = entry["graph"]
            grounded.validate(graph, parent["format"])
            ocr = unique_op(graph, "read_ocr")
            if graph["nodes"][unique_op(graph, "oven_readout")]["inputs"] != [ocr]:
                raise ValueError("Invalid OCR export")
            pixels = grounded.evaluate(graph, {"domain":"oven"}, {"image":image}, output_node=ocr, timed=True)
            observed = pixels[1][ocr]
            extend(trace, parent, pixels[0])
            scales = displayed(observed)
            if set(scales) == {target}:
                value = scales[target]
                trace["bindings"].update(source_unit=target, number=value)
                trace["pathways"].append({"role":"oven pixels","contract":parent,"contract_id":contract_id(parent)})
                trace["result"] = value
                return {"answer":f"{value} °{target}", "trace":trace, "lines":observed,
                        "reason":"Labelled oven reading already uses the requested unit"}
        if not qualification:
            matching = matching_targets(store.path,parent,role,input_type,output_type)
            if len(matching)>1:
                raise ValueError("Several validated oven links match this request")
            if matching and matching[0] != contract_id(child):
                # Only an alternate endpoint needs its canonical contract to label the trace.
                endpoint = store.lookup_id(matching[0], include_evidence=False)
                if endpoint is None:
                    raise ValueError("Missing admitted pathway for persisted temperature endpoint")
                child = endpoint["contract"]
        records = []
        for contract, task in ((parent,"oven pixels"),(child,"temperature conversion")):
            rec = store.lookup_execution(contract)
            if not rec or not rec.get("graph"):
                raise ValueError("Missing admitted pathway: " + contract["operation"])
            grounded.validate(rec["graph"],contract["format"])
            trace["pathways"].append({"role":task,"contract":contract,"contract_id":contract_id(contract)})
            records.append(rec["graph"])
        trace["link"]["registered"] = resolve(store.path,parent,role,child,input_type,output_type)
        if not qualification and not trace["link"]["registered"]:
            raise ValueError("No validated oven-to-temperature link for this direction")
        oven, temperature = records
        ocr, start = ports(oven,temperature,source)
        out_node = temperature["nodes"][temperature["output"]]
        if pixels is None:
            pixel_trace, values = grounded.evaluate(oven,{"domain":"oven"},{"image":image},output_node=ocr,timed=True)
            extend(trace, parent, pixel_trace)
            observed = values[ocr]
            scales = displayed(observed)
        if source not in scales:
            raise ValueError("Display lacks a reading in the source unit " + source)
        binding = {"domain":"temperature","source_unit":source,"number":scales[source]}
        trace["bindings"]["number"] = scales[source]
        result, values = grounded.evaluate(temperature,binding,{},timed=True)
        number = Fraction(values[out_node["inputs"][1]])
        extend(trace, child, result)
        trace["edges"].append({"from":f"{contract_id(parent)}/{ocr}","to":f"{contract_id(child)}/{start}",
                               "type":input_type,"role":role,"adapter":"single labelled setting from OCR lines"})
        trace["link"]["used"] = not qualification
        if target in scales and Fraction(scales[target]) != number:
            raise ValueError("The digital readouts disagree with the conversion")
        trace["link"]["accepted"] = not qualification
        trace["result"] = display(number)
        return {"answer":result["answer"],"trace":trace,"lines":observed,
                "reason":"The admitted oven OCR export supplied a labelled setting to the linked temperature graph"}
    except grounded.EXPECTED_ERRORS as exc:
        return {"answer":None,"trace":trace,"lines":observed,"reason":str(exc)}
