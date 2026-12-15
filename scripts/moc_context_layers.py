"""Presentation contexts inferred from admission contracts and typed graph operations."""
from collections import defaultdict


PRICES = "Prices & quantities"
IMAGES = "Image interpretation"
IMAGE_GENERATION = "Image generation"
UNITS = "Measurement & units"
TIME = "Dates & time"
COLORS = {IMAGE_GENERATION: "#8ecfe3", PRICES: "#83d7ad", IMAGES: "#93bff1", UNITS: "#d7b48a", TIME: "#c2a9db"}
DOMAIN_CONTEXT = {
    "percentage_change": PRICES, "purchase_adjustment": PRICES, "retail": PRICES,
    "temperature": UNITS, "temperature_conversion": UNITS, "calendar": TIME,
    "scene_generation": IMAGE_GENERATION,
    "event_scope": "People & events",
    "text_relation": "People & events",
    "museum": IMAGES, "radio": IMAGES, "oven": IMAGES,
}


def memberships(record):
    domain = record.contract["domain"]
    primary = DOMAIN_CONTEXT.get(domain, "Domain · " + domain.replace("_", " ").capitalize())
    reasons = {primary: f"Recorded contract domain  ·  {domain}"}
    if record.decoded and record.decoded.get("kind") in ("math", "economics", "python"):
        reasons["Goods-tax app components"] = "Typed input or output used by the application builder"
    if domain == "clarification":
        operation = record.contract.get("operation")
        if operation == "percentage_missing_base":
            reasons[PRICES] = "Clarification condition for a percentage change"
        elif operation in ("oven_missing_image", "oven_unreadable_setting"):
            reasons[IMAGES] = "Clarification condition for an oven image"
    if not record.graph or record.graph["schema"] != "anpm.grounded-dag.v1":
        return reasons
    if "read_ocr" in record.program:
        reasons[IMAGES] = "Recorded image-reading operation  ·  read_ocr"
    for op in ("equivalent_scales", "subtract_mhz", "worked_conversion"):
        if op in record.program:
            reasons[UNITS] = "Recorded measurement operation  ·  " + op
            break
    return reasons


def definition(record, i):
    """Only compare operations sharing the same compiled opcode vocabulary."""
    if record.graph is None:
        return None
    node = record.graph["nodes"][i]
    return record.graph["schema"], node["op"], node.get("value")


class ContextIndex:
    def __init__(self, records):
        self.layers = defaultdict(list)
        self.members = defaultdict(list)
        self.tags = {}
        self.definitions = defaultdict(set)
        self.occurrences = defaultdict(list)
        for rec in records:
            tags = memberships(rec)
            self.tags[rec.key] = tags
            self.layers[next(iter(tags))].append(rec)
            for name in tags:
                self.members[name].append(rec)
            for i in range(rec.step_count):
                signature = definition(rec, i)
                if signature:
                    self.occurrences[signature].append(f"{rec.key}/{i}")
                    self.definitions[rec.contract["domain"]].add(signature)

    def overlaps(self, domain):
        own = self.definitions.get(domain, set())
        for other, names in sorted(self.definitions.items()):
            common = own & names
            if other != domain and common:
                labels = {f"{op} {value}" if value is not None else op for _, op, value in common}
                yield other.replace("_", " ").capitalize() + "   ·   " + ", ".join(sorted(labels))

    def primary_groups(self, focus=None):
        if focus is not None:
            return {focus: self.members.get(focus, [])}
        # Keep the two largest active contexts near the top of the overview.
        return dict(sorted(self.layers.items(), key=lambda row: (-len(row[1]), row[0])))
