"""Frozen English calendar-path experiment. All datetimes entering the engine are instants."""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
from hashlib import sha256
from math import exp
import json
import re
from time import perf_counter_ns
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


HEADS = ("domain", "reference", "format")
ZONES = {
    "tokyo": "Asia/Tokyo", "asia/tokyo": "Asia/Tokyo", "japan": "Asia/Tokyo",
    "los angeles": "America/Los_Angeles", "america/los_angeles": "America/Los_Angeles",
    "new york": "America/New_York", "america/new_york": "America/New_York",
    "london": "Europe/London", "europe/london": "Europe/London",
    "utc": "UTC", "etc/utc": "UTC",
}
ZONE_RE = re.compile(r"(?<![\w/])(?:" + "|".join(map(re.escape, sorted(ZONES, key=len, reverse=True))) + r")(?![\w/])", re.I)
DATE_RE = re.compile(r"(?<![\w-])\d{4}-\d{2}-\d{2}(?![\w-])")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
OFFSETS = {"today": 0, "tomorrow": 1, "yesterday": -1, "explicit": 0}
# Input and output types are part of the primitive ABI. Implementations are supplied.
TYPES = {"local_date": ("frame", "date"), "explicit_date": ("frame", "date"),
         "shift_days": ("date", "date"), "iso": ("date", "text"), "weekday_iso": ("date", "text")}
FORMS = {
    "today": ("today", "this day", "the current date", "the current local day"),
    "tomorrow": ("tomorrow", "the next day", "the day after today", "one day from today"),
    "yesterday": ("yesterday", "the previous day", "the day before today", "one day before today"),
    "explicit": ("2019-04-12", "2022-06-25", "2023-03-17", "2018-02-04"),
}
FIELDS = {"iso": ("the ISO date", "the date in ISO format", "a YYYY-MM-DD date", "the ISO calendar date"),
          "weekday_iso": ("the weekday and ISO date", "the day of the week and ISO date",
                          "the weekday name and YYYY-MM-DD date", "the day name with the ISO date")}
NEGATIVE = (
    "Translate the question what day is today into French", "What was the date of my meeting yesterday?",
    "What's the weather in Tokyo tomorrow?", "Explain how to format an ISO date", "Write code to find a weekday",
    "Schedule my next appointment tomorrow", "Which ISO country code belongs to Japan?", "Add two and eight",
    "Remind me tomorrow to check on the date", "Count weekdays between my appointments", "Tell a joke",
    "Is tomorrow a holiday?", "What happened on 2019-04-12?", "Write an email with the date",
    "Find the weekday of our previous meeting", "What time will my flight arrive in Los Angeles?",
)
# These four demonstrations supply the only supervised complete program shapes.
DEMONSTRATIONS = {
    ("local", False, "iso"): ("local_date", "iso"),
    ("local", True, "iso"): ("local_date", "shift_days", "iso"),
    ("literal", False, "iso"): ("explicit_date", "iso"),
    ("literal", False, "weekday_iso"): ("explicit_date", "weekday_iso"),
}
LABELS = {"domain": ("calendar", "other"), "reference": tuple(FORMS), "format": tuple(FIELDS)}


def training_rows():
    rows = []
    examples = ("Give me {} for {}{}.", "Show {} for {}{}.", "Print {} for {}{}.",
                "I need {} for {}{}.", "Please return {} for {}{}.")
    for ref, spans in FORMS.items():
        for fmt, fields in FIELDS.items():
            if ref != "explicit" and fmt == "weekday_iso":
                continue
            for i, span in enumerate(spans):
                for j, field in enumerate(fields):
                    zone = (" in Tokyo", " in Los Angeles", "", " in UTC")[(i+j) % 4] if ref != "explicit" else ""
                    text = examples[(i+j) % len(examples)].format(field, span, zone)
                    rows.append(dict(text=text, domain="calendar", reference=ref, format=fmt,
                                     reference_span=span, format_span=field))
    rows.extend(dict(text=text, domain="other", reference=None, format=None, reference_span=None,
                     format_span=None) for text in NEGATIVE)
    for index, row in enumerate(rows):
        row["id"] = f"demo-{index + 1:03}"
        if row["domain"] == "calendar":
            ref = row["reference"]
            key = ("literal" if ref == "explicit" else "local", bool(OFFSETS[ref]), row["format"])
            row["observed_program"] = list(DEMONSTRATIONS[key])
    return rows


def normalize_text(text):
    text = DATE_RE.sub(" literaldate ", text.lower().replace("’", "'"))
    text = ZONE_RE.sub(" zone ", text)
    return " ".join(re.findall(r"[a-z]+(?:-[a-z]+)*|\d+", text))


def _features(text):
    words = text.split()
    return set(words) | {a+" "+b for a,b in zip(words, words[1:])}


def _head_features(text, head):
    if head == "domain":
        # Domain should be invariant to argument order, particular dates and cities.
        return set(text.split()) - {"zone", "literaldate"}
    return _features(text)


def _wire(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode()


class NgramRouter:
    """Independent unigram/bigram multinomial logistic models with span supervision."""
    min_scores = {"domain": .52, "reference": .5, "format": .54}
    min_margins = {"domain": .05, "reference": .08, "format": .06}

    def __init__(self, rows, weights=None):
        self.weights = weights if weights is not None else self._fit(rows)

    @staticmethod
    def _fit(rows):
        weights = {}
        for head in HEADS:
            classes = LABELS[head]
            training = sorted({(normalize_text(r["text" if head == "domain" else head+"_span"]), r[head])
                               for r in rows if r[head] is not None})
            # Balance the heads' classes and deduplicate span supervision.
            counts = Counter(c for _,c in training)
            samples = [(_head_features(t, head), classes.index(c), 1/(len(classes)*counts[c])) for t,c in training]
            table = {f:[0.0]*len(classes) for f in sorted(set.union(*(s[0] for s in samples)))}
            for _ in range(90):
                grads = {f:[0.0]*len(classes) for f in table}
                for features, target, weight in samples:
                    logits = [sum(table[f][i] for f in sorted(features)) for i in range(len(classes))]
                    peak = max(logits)
                    numerators = [exp(v-peak) for v in logits]
                    denominator = sum(numerators)
                    err = [weight*((i == target)-n/denominator) for i,n in enumerate(numerators)]
                    for f in features:
                        for i,d in enumerate(err):
                            grads[f][i] += d
                for f, values in table.items():
                    for i in range(len(classes)):
                        values[i] += .9*(grads[f][i] - .004*values[i])
            weights[head] = {f:[round(v,6) for v in vals] for f,vals in table.items()}
        return weights

    def predict(self, normalized):
        features = _features(normalized)
        scores, additions = {}, 0
        for head, table in self.weights.items():
            classes = LABELS[head]
            active = sorted(_head_features(normalized, head).intersection(table))
            logits = [sum(table[f][i] for f in active) for i in range(len(classes))]
            peak = max(logits)
            probs = [exp(x-peak) for x in logits]
            scores[head] = {label:p/sum(probs) for label,p in zip(classes,probs)}
            additions += len(active)*len(classes)
        return scores, {"router":"linear_ngram", "features":len(features), "score_additions":additions,
                        "softmax_exp":sum(map(len, LABELS.values())), "neural_macs":0}

    def manifest(self):
        return {"kind":"linear_ngram", "weights":self.weights,
                "min_scores":self.min_scores, "min_margins":self.min_margins}


GUARD_WORDS = set("""a after along an and answer as at before both by calendar can city clock current currently
 date dated day days display do does for formatted from full give i in include including in the into is iso it
 its just kindly local locally me month name named need next now of on one only or output please present print
 provide report return s show state tell that the then this to today tomorrow using want what which will with would
 write year yesterday you your zone timezone literaldate yyyy-mm-dd following previous weekday week dayname numeric
 format formatted number notation written look like will be world exactly and also say list get""".split())
# This guard deliberately limits the prototype's accepted language and output contract.
REF_TERMS = {key:tuple(sorted({normalize_text(s) for s in values}, key=len, reverse=True))
             for key,values in FORMS.items()}
REF_TERMS["today"] += ("now",)
REF_TERMS["tomorrow"] += ("the following day",)
FMT_WEEK = re.compile(r"\b(weekday|day of (?:the )?week|day name|dayname|name of (?:the )?day)\b")
FMT_ISO = re.compile(r"\b(iso|yyyy-mm-dd)\b")
BLOCKED = re.compile(r"\b(?:not|never|unless|except|without|translate|translation|translat\w*|quote|meeting|appointment|weather|holiday|business|flight|last|previously|instead|if|why|code|example|explain|does .*mean|or)\b", re.I)


def _anchors(normalized):
    hits = []
    for ref,terms in REF_TERMS.items():
        for term in terms:
            for m in re.finditer(r"\b"+re.escape(term)+r"\b", normalized):
                hits.append((m.start(), m.end(), ref))
    # E.g. "the day after today" is one anchor and contains the word "today".
    hits.sort(key=lambda h: -(h[1]-h[0]))
    kept = []
    for a,b,ref in hits:
        if all(b <= x or a >= y for x,y,_ in kept):
            kept.append((a,b,ref))
    return {r for _,_,r in kept}


def _rule_scores(text):
    anchors = _anchors(text)
    winners = {"domain":"calendar","reference":next(iter(anchors)) if len(anchors)==1 else None,
               "format":"weekday_iso" if FMT_WEEK.search(text) else "iso"}
    return {h:{l:float(winners[h]==l) for l in labels} for h,labels in LABELS.items()}


def _binding_error(prompt, normalized, winners, default_zone):
    if winners["domain"] != "calendar":
        return None, "Router selected a non-calendar request"
    if not normalized or BLOCKED.search(prompt) or re.search(r'["“”!?]{2}|["“”]|[;:=+<>]', prompt):
        return None, "Unsupported instruction, quotation or condition"
    if any(ord(c)>127 and c not in "’–—" for c in prompt):
        return None, "English single-turn calendar wording required"
    unknown = sorted(set(normalized.split()) - GUARD_WORDS - {"iso", "yyyy-mm-dd"})
    if unknown:
        return None, "Unsupported words or unresolved bindings: " + ", ".join(unknown[:6])
    if re.search(r"\b(?:years?|months?|hours?|minutes?|weeks?|days)\b", normalized.replace("day of the week", "").replace("day of week", "")):
        return None, "Unsupported calendar unit or interval"
    if len(re.findall(r"\bzone\b",normalized))>1:
        return None, "Multiple zones in one calendar request"
    ref = winners["reference"]
    anchors = _anchors(normalized)
    if anchors != {ref}:
        return None, "Reference words and predicted reference do not agree uniquely"
    # 'in <unrecognized location>' cannot be silently replaced by the default zone.
    if re.search(r"\b(?:in|for)\s+(?:the\s+)?(?:city|time\s*zone)\s*$",normalized):
        return None, "Missing timezone binding"
    matches = DATE_RE.findall(prompt)
    if len(matches) != int(ref=="explicit"):
        return None, "Conflicting or missing literal date"
    if matches:
        try:
            date.fromisoformat(matches[0])
        except ValueError:
            return None, "Invalid calendar date"
    has_week = bool(FMT_WEEK.search(normalized))
    if not FMT_ISO.search(normalized):
        return None, "This experiment requires an explicit ISO date output"
    fmt = "weekday_iso" if has_week else "iso"
    if winners["format"] != fmt:
        return None, "Requested fields and predicted format disagree"
    z = ZONE_RE.search(prompt)
    zone = ZONES[z.group().lower()] if z else default_zone
    try:
        ZoneInfo(zone)
    except (ValueError,TypeError,ZoneInfoNotFoundError):
        return None, "Unrecognized timezone"
    return {"reference":ref, "zone":zone, "offset_days":OFFSETS[ref],
            "format":fmt, "literal_date":matches[0] if matches else None}, None


def _demo_key(bindings):
    return ("literal" if bindings["reference"]=="explicit" else "local",
            bool(bindings["offset_days"]), bindings["format"])


def _join(program):
    return list(zip(program, program[1:]))


def _compose(bindings, primitives):
    """Breadth-first search using supplied type signatures and binding preconditions."""
    source, shift, fmt = _demo_key(bindings)
    initial = ("frame", False)
    queue = deque([(initial, [])])
    seen = {initial}
    while queue:
        (kind, shifted), plan = queue.popleft()
        if kind=="text":
            return plan
        for op in primitives:
            required, emitted = TYPES[op]
            if required != kind:
                continue
            if op in ("explicit_date","local_date") and (op=="explicit_date") != (source=="literal"):
                continue
            if op=="shift_days" and (shifted or not shift):
                continue
            if emitted=="text" and (shift != shifted or op != fmt):
                continue
            after = (emitted, shifted or op=="shift_days")
            if after not in seen:
                seen.add(after)
                queue.append((after,plan+[op]))
    return []


def _apply(op, value, bindings):
    if op=="local_date":
        return value.astimezone(ZoneInfo(bindings["zone"])).date()
    if op=="explicit_date":
        return date.fromisoformat(bindings["literal_date"])
    if op=="shift_days":
        return value+timedelta(days=bindings["offset_days"])
    if op=="iso":
        return value.isoformat()
    if op=="weekday_iso":
        return WEEKDAYS[value.weekday()]+", "+value.isoformat()
    raise ValueError("Unregistered primitive: " + op)


def _direct(instant, bindings):
    value = (date.fromisoformat(bindings["literal_date"]) if bindings["reference"]=="explicit"
             else instant.astimezone(ZoneInfo(bindings["zone"])).date())
    value += timedelta(days=bindings["offset_days"])
    return (WEEKDAYS[value.weekday()]+", " if bindings["format"]=="weekday_iso" else "")+value.isoformat()


def _display(value):
    return value.isoformat() if isinstance(value,(date,datetime)) else value


class CalendarMoC:
    # Reproduce the frozen calendar study. Desktop subclasses use the live input limit.
    max_prompt_chars = 512

    def __init__(self, predictor=None, *, training_data=None):
        self.rows = training_rows() if training_data is None else training_data
        self.predictor = predictor if predictor is not None else NgramRouter(self.rows)
        self.whole_programs = {}
        provenance = defaultdict(list)
        for row in self.rows:
            if row["domain"] != "calendar":
                continue
            key = _demo_key({"reference":row["reference"], "offset_days":OFFSETS[row["reference"]],
                             "format":row["format"]})
            plan = tuple(row["observed_program"])
            if self.whole_programs.setdefault(key, plan) != plan:
                raise ValueError("Conflicting training programs for a single query contract")
            for op in plan:
                provenance[op].append(row["id"])
        self.programs = sorted(set(self.whole_programs.values()))
        self.primitives = tuple(sorted({p for plan in self.programs for p in plan}))
        self.junctions = sorted({edge for p in self.programs for edge in _join(p)})
        self.graph = {"primitives":{p:{"input_type":TYPES[p][0],"output_type":TYPES[p][1],
            "provenance":"supplied calendar primitive", "training_count":len(provenance[p]),
            "example_id":provenance[p][0]} for p in self.primitives},
            "training_programs":[list(p) for p in self.programs],"training_junctions":[list(e) for e in self.junctions]}
        self.graph_bytes = len(_wire(self.graph))
        self._artifact = {"schema":"anpm.calendar.v1", "graph":self.graph, "router":self.predictor.manifest(),
                          "training_rows":self.rows}
        self.fingerprint = sha256(_wire(self._artifact)).hexdigest()

    def artifact(self):
        return self._artifact

    @classmethod
    def from_artifact(cls, artifact):
        if artifact.get("schema") != "anpm.calendar.v1" or artifact["router"]["kind"] != "linear_ngram":
            raise ValueError("Unsupported calendar artifact")
        router = NgramRouter(artifact["training_rows"], weights=artifact["router"]["weights"])
        restored = cls(predictor=router, training_data=artifact["training_rows"])
        if restored.artifact() != artifact:
            raise ValueError("Calendar signatures or classifier settings are incompatible")
        return restored

    def manifest(self):
        return {"schema":"anpm.calendar.v1","sha256":self.fingerprint,"training_rows":self.rows,
                "training_programs":self.graph["training_programs"], "training_junctions":self.graph["training_junctions"],
                "graph_bytes":self.graph_bytes,"router_bytes":len(_wire(self._artifact["router"])),
                "artifact_bytes":len(_wire(self._artifact)), "artifact_encoding":"canonical UTF-8 JSON",
                "slot_supervision":"labeled spans for reference and format; full-utterance domain labels",
                "scope":"single-turn English, explicit ISO or weekday-plus-ISO; finite verified vocabulary"}

    def run(self, prompt, instant, *, default_zone="Asia/Tokyo", variant="compose", on_event=None):
        if variant not in {"compose","whole","direct","rules"}:
            raise ValueError("Unknown calendar experiment variant")
        if not isinstance(instant,datetime) or instant.utcoffset() is None:
            raise ValueError("Calendar input requires a timezone-aware datetime")
        begin = perf_counter_ns()
        previous = begin
        stages = []
        result = {"accepted":False,"answer":None,"reason":None,"bindings":{},"program":[],
                  "training_junctions":self.graph["training_junctions"],"new_junctions":[],"stages":stages,
                  "router_work":{},"graph":self.graph,"artifact_sha256":self.fingerprint,"variant":variant}

        def stage(name,label,status,details):
            nonlocal previous
            end = perf_counter_ns()
            entry = {"name":name,"label":label,"status":status,"details":details,"elapsed_us":(end-previous)/1000}
            stages.append(entry)
            if on_event:
                on_event(entry)
            previous = perf_counter_ns()

        def finish(reason=None):
            if reason:
                result["reason"] = reason
                stage("abstain","Gate abstained","abstain",{"reason":reason})
            else:
                result["accepted"] = True
                stage("finish","Answer returned","ok",{"answer":result["answer"]})
            result["elapsed_us"] = (perf_counter_ns()-begin)/1000
            return result

        if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>self.max_prompt_chars:
            return finish("Empty or oversized request")
        normalized = normalize_text(prompt)
        stage("normalize","Normalize request","ok",{"source":prompt,"normalized":normalized,
              "clock_in_router_input":False})
        if variant=="rules":
            scores,work = _rule_scores(normalized),{"router":"lexical_rules","neural_macs":0}
        else:
            scores,work = self.predictor.predict(normalized)
        winners,margins = {},{}
        for head in HEADS:
            ranked = sorted(scores[head].items(), key=lambda pair:-pair[1])
            winners[head] = ranked[0][0]
            margins[head] = ranked[0][1]-(ranked[1][1] if len(ranked)>1 else 0)
        result["router_work"] = work
        stage("route","Recognize context and fields","ok",{"winners":winners,"scores":scores,"margins":margins,
              "work":work,"score_kind":"classifier output; uncalibrated"})
        for head in HEADS:
            scores_min = getattr(self.predictor,"min_scores", NgramRouter.min_scores)
            gaps_min = getattr(self.predictor,"min_margins", NgramRouter.min_margins)
            if scores[head][winners[head]]<scores_min[head] or margins[head]<gaps_min[head]:
                return finish(f"Insufficient {head} score or margin")
        bindings,err = _binding_error(prompt,normalized,winners,default_zone)
        if err:
            return finish(err)
        result["bindings"] = bindings
        stage("bind","Validate arguments","ok",bindings.copy())
        if variant=="direct":
            result["answer"] = _direct(instant, bindings)
            stage("direct","Prewritten calendar executor","ok",{"source":"fixed baseline","output_value":result["answer"]})
            return finish()
        if variant=="whole":
            plan = list(self.whole_programs.get(_demo_key(bindings), ()))
        else:
            plan = _compose(bindings, self.primitives)
        if not plan:
            return finish("No observed complete program" if variant=="whole" else "No compatible typed program")
        novel = [list(pair) for pair in _join(plan) if pair not in self.junctions]
        result.update(program=plan,new_junctions=novel)
        stage("plan","Select compatible fragments","ok",{"program":plan,"new_junctions":novel,
              "training_junctions":result["training_junctions"], "observed_whole_program":tuple(plan) in self.programs,
              "source":"whole training programs" if variant=="whole" else "type and binding search"})
        value = instant
        for op in plan:
            prior = {"instant":instant.isoformat(),"zone":bindings["zone"]} if op=="local_date" else _display(value)
            if op=="explicit_date":
                prior = bindings["literal_date"]
            if op=="shift_days":
                prior = {"date":prior,"offset_days":bindings["offset_days"]}
            try:
                value = _apply(op,value,bindings)
            except (OverflowError, ValueError) as exc:
                return finish("Calendar operation rejected its input: "+str(exc))
            stage(op,op.replace("_"," ").title(),"ok",{"primitive":op,"input_type":TYPES[op][0],"input_value":prior,
                  "output_type":TYPES[op][1],"output_value":_display(value),"source":"supplied calendar primitive"})
        result["answer"] = value
        return finish()
