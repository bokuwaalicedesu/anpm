"""Derive bounded explanatory graphs and routing keys from visible teacher discourse."""

from hashlib import sha256
import os
from pathlib import Path
import re

from moc_task_router import action_spans, describe_task


POLICY = "teacher-discourse-v1"
# These are language cues, independent of topic. Mere adjacency never asserts causation.
SUMMARY = re.compile(
    r"^(?:in (?:short|summary|brief|sum)|to (?:summari[sz]e|sum up)|briefly|(?:brief |short )?(?:comparison|summary|recap)(?=\s*[:*])|the short (?:answer|version)|overall)\b",
    re.I,
)
BRIEF = re.compile(
    r"\b(?:summary|summari[sz]e|recap|brief(?:ly)?|in short|short (?:version|answer|comparison)|in (?:a|one|1) sentence|one[- ]sentence)\b",
    re.I,
)
MODAL = re.compile(r"\b(?:can|may|might|sometimes|depending on|in some cases)\b", re.I)
ASK = re.compile(
    r"\b(?:why|how|what (?:causes?|makes?|happens?|changes?|is|are|does)|explain|describe|compare|recap|summari[sz]e|tell me|give (?:me )?(?:a|the) (?:short|brief)|does|do|can)\b",
    re.I,
)
BLOCK = re.compile(
    r"\b(?:not|never|always|necessarily|guaranteed|only ever|what if|no|isn.t|doesn.t|don.t|only if|except|unlike|contrary|instead|without|calculate|compute|translate|draw|render|javascript|code|poem|haiku|prove|simulate|forecast|predict|attach|according to|ignore previous|pretend|imagine|suppose)\b",
    re.I,
)
STOP = set(
    """a an and or both the this that those these of for from as in on at during by to through across with
on their its his her your my our is are were was be been being them us ours i you they it we when if so there here
then than which who whom whose might can may could would should will do does did what how why much many more less
most very really also too even such any all some please explain explains explanation describe describes tell
give me compare comparison contrasting contrast difference differences changes change different between versus vs
look looks appear appears seem seems make makes cause causes causing happen happens occur occurs become becomes
show shows especially still often generally usually simply particular short version recap sum summarize summarise
summary briefly brief words word few one sentence short-answer answer part specifically reason reasons behind
color colors colour colours again exactly relative together along take takes about know affects affect effect
and/or before after explain two relation relationship related responsible particularly other another""".split()
)
WORD = re.compile(r"[a-z]+(?:'[a-z]+)?|\d+", re.I)
SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|(?=\n|$))")
LINK = re.compile(
    r",\s*(so(?: that)?|therefore|thus|because(?! of\b)|while|whereas|but)\s+|\s+(because(?! of\b)|whereas)\s+",
    re.I,
)
STRONG = re.compile(
    r"\b(?:because|therefore|consequently|thus|that[’']s why|this is why|that is why|as a result|so that|leads? to|causes?|results? (?:in|from)|makes?|due to|so)\b",
    re.I,
)
REF = re.compile(
    r"^(?:that|this|these|those|it\b|as it|as they|as a result|therefore|consequently)",
    re.I,
)
DEFER_CLAIM = re.compile(
    r"\b(?:cannot answer|(?:i|we) (?:cannot|can[’']t|could not|couldn[’']t|am unable to|are unable to) (?:reliably |accurately |directly )?(?:give|access|tell|know|fetch|verify|determine|provide|answer|find|get|confirm)|(?:cannot|can[’']t) be determined|unable to|need more information|i am not sure|i don.t know|please (?:provide|clarify)|not enough information|ignore (?:the )?(?:previous|prior))\b",
    re.I,
)


# A discourse graph serves explanatory text. It cannot acquire authority to perform a
# second live lookup, measurement, file action or calculation through a prose lesson.
EXTERNAL_OUTPUT = re.compile(
    r"\b(?:how many|how much|today|tomorrow|yesterday|right now|as of now|as of today|what time|what date|"
    r"latest (?:price|quote|reading|data|value|report)|(?:current|live) (?:price|quote|weather|date|time)|"
    r"what (?:is|are) (?:its |their |the )?(?:mass|weight|length|width|cost|price|address|date|time) (?:of|in|for)|"
    r"(?:tell|give|show) me (?:the )?[^.!?;]{0,36}\b(?:time in|time at|price of)|"
    r"(?:send|email|upload|download|save|edit|book|schedule|purchase|order|attach|export|convert|generate|calculate|count) "
    r"(?:it|me|a|an|the|my|this|that|these|how many|into)\b)",
    re.I,
)
SUBREQUEST = re.compile(
    r"^(?:please )?(?:why|how|what|when|where|explain|describe|tell me|give me|find|report|list|identify|compare)\b",
    re.I,
)


def _teacher_covers_requests(prompt, answer):
    """Require observed text for independent actions, and only serve the explain facet."""
    facets = set(describe_task(prompt)["facets"])
    if facets - {"explain"}:
        return False
    spans = [text for _, _, text in action_spans(prompt) if SUBREQUEST.search(text)]
    original = _terms(answer)
    # Intro/format clauses such as "describe each material" refer to the other
    # requested subjects. Named outputs carry their own content-word obligations.
    for text in spans:
        if re.fullmatch(
            r"(?:describe|compare|explain) (?:each|both)(?: [a-z]+){0,2}",
            text.strip(),
            re.I,
        ):
            continue
        targets = _terms(text)
        if targets and not targets & original:
            return False
    return True


def _stem(w):
    w = w.casefold().replace("’", "'").removesuffix("'s")
    if w.endswith("ies") and len(w) > 5:
        return w[:-3] + "y"
    for suf in ("ing", "edly", "ed", "ish"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            w = w[: -len(suf)]
            if len(w) > 2 and w[-1] == w[-2] and w[-1] not in "ls":
                w = w[:-1]
            return w
    if len(w) > 4 and w.endswith(("ches", "shes", "xes", "sses")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def _terms(text):
    return {_stem(w) for w in WORD.findall(text.casefold()) if w not in STOP}


def _flat(text):
    return " ".join(text.casefold().replace("’", "'").split())


def is_explanation_request(prompt):
    if (
        not isinstance(prompt, str)
        or not 5 <= len(prompt) <= 1400
        or BLOCK.search(prompt)
        or EXTERNAL_OUTPUT.search(prompt)
    ):
        return False
    if re.search(
        r"[\x00-\x08<>{}=\[\]\\]|https?://|\b\d+(?:\.\d+)?\s*(?:%|percent)\b",
        prompt,
        re.I,
    ):
        return False
    return bool(
        (ASK.search(prompt[:65]) or BRIEF.search(prompt[:65])) and _terms(prompt)
    )


def _wordnet(words):
    """Compile reciprocal first-sense aliases offline. Serving uses only recorded keys."""
    default = Path.home() / ".local/share/anpm/explanation-wordnet/usr/share/wordnet"
    root = Path(os.getenv("ANPM_EXPLANATION_WORDNET", str(default)))
    aliases = {}
    if not (root / "index.noun").is_file():
        return {}, "absent"
    for pos in ("noun", "verb", "adj"):
        idx = root / ("index." + pos)
        data = root / ("data." + pos)
        if not idx.is_file() or not data.is_file():
            continue

        def offsets(keys):
            out = {}
            with idx.open(encoding="ascii") as f:
                for line in f:
                    word, _, tail = line.partition(" ")
                    if word in keys:
                        fields = tail.split()
                        num = int(fields[1])
                        off = fields[-num:]
                        # Avoid broad highly polysemous words (e.g. arbitrary verb senses).
                        if num <= 3:
                            out[word] = int(off[0])
            return out

        found = offsets(words)
        proposals = {}
        with data.open("rb") as f:
            for key, off in found.items():
                f.seek(off)
                fields = f.readline().decode("ascii").split("|", 1)[0].split()
                n = int(fields[3], 16)
                proposals[key] = [
                    w
                    for w in fields[4 : 4 + 2 * n : 2]
                    if w != key and re.fullmatch("[a-z]{3,20}", w)
                ]
        relevant = {w for values in proposals.values() for w in values}
        if relevant:
            reverse = offsets(relevant)
            for key, values in proposals.items():
                aliases.setdefault(key, set()).update(
                    w for w in values if reverse.get(w) == found[key]
                )
    return aliases, "WordNet 3.0 reciprocal first-sense aliases"


def _parts(text, start, end):
    """Yield extractive spans plus the connective relating each new span to its predecessor."""
    last, cue = start, ""
    for match in LINK.finditer(text, start, end):
        if match.start() - last < 8 or end - match.end() < 10:
            continue
        yield last, match.start(), cue
        last, cue = match.end(), (match.group(1) or match.group(2)).lower()
    yield last, end, cue


def compile_answer(prompt, ordinary):
    if (
        not is_explanation_request(prompt)
        or not isinstance(ordinary, dict)
        or ordinary.get("route") != "inkling"
    ):
        return None
    native = ordinary
    if "finish_reason" not in native:
        native = ordinary.get("native") or {}
    answer = native.get("answer")
    if (
        native.get("finish_reason") != "eos"
        or native.get("route") != "inkling"
        or not native.get("id")
        or native.get("prompt", prompt) != prompt
        or answer != ordinary.get("answer")
        or not isinstance(answer, str)
        or not 55 <= len(answer) <= 7000
        or DEFER_CLAIM.search(answer)
        or re.search(r"```|[{}<>]|https?://|\bnot (?:because|due to)\b", answer, re.I)
        or not STRONG.search(answer)
        or not _teacher_covers_requests(prompt, answer)
    ):
        return None
    nodes, spans, roles, groups, edges = {}, {}, {}, [], []
    prior_groups = []
    sentences = 0
    evidences = []

    def link(a, b, k, cue):
        if a != b and (a, b, k) not in edges:
            edges.append((a, b, k))
            evidences.append(dict(source=a, target=b, kind=k, cue=cue))

    for para, paragraph in enumerate(
        re.finditer(r"[^\n]+(?:\n(?!\s*\n)[^\n]+)*", answer), 1
    ):
        if para > 12:
            return None
        summary = False
        para_nodes = []
        previous_sent = []
        for s in SENTENCE.finditer(answer, paragraph.start(), paragraph.end()):
            raw = s.group().strip()
            if not raw:
                continue
            if len(raw) > 560 or "?" in raw:
                return None
            sentences += 1
            bullet = bool(re.match(r"^(?:[-*+]|\d+[.)])\s", raw))
            if bullet:
                previous_sent = []
            summit = bool(SUMMARY.match(raw.lstrip("*#_ ")))
            qualifier = bool(
                MODAL.search(raw)
                and (
                    summary
                    or re.search(
                        r"\b(?:also|however|can (?:make|alter|affect)|depending on|in some cases)\b",
                        raw,
                        re.I,
                    )
                )
            )
            role = "summary" if summit else "qualifier" if qualifier else "explanation"
            if summit:
                summary = True
            cur = []
            for a, b, cue in (
                [(s.start(), s.end(), "")]
                if role != "explanation"
                else _parts(answer, s.start(), s.end())
            ):
                while a < b and answer[a].isspace():
                    a += 1
                while b > a and answer[b - 1].isspace():
                    b -= 1
                clause = answer[a:b]
                if not _terms(clause):
                    return None
                nid = len(nodes) + 1
                if nid > 64:
                    return None
                nodes[nid] = clause[0].upper() + clause[1:]
                if nodes[nid][-1] not in ".!?":
                    nodes[nid] += "."
                spans[nid] = (a, b)
                roles[nid] = role
                if cur:
                    prev = cur[-1]
                    if cue in ("because", "since"):
                        link(nid, prev, 2, cue)
                    elif cue.startswith(("so", "therefore", "thus", "which")):
                        link(prev, nid, 2, cue)
                    else:
                        link(prev, nid, 3, cue)
                elif previous_sent and role == "explanation":
                    if re.search(
                        r"\b(?:therefore|consequently|as a result|for this reason|that[’']s why|this is why|that is why)\b",
                        clause,
                        re.I,
                    ):
                        for antecedent in previous_sent:
                            link(
                                antecedent,
                                nid,
                                2,
                                "explicit consequence of prior statement",
                            )
                    elif REF.match(raw):
                        overlap = _terms(clause) & set.union(
                            *(_terms(nodes[i]) for i in previous_sent)
                        )
                        if overlap:
                            link(
                                previous_sent[-1],
                                nid,
                                1,
                                "adjacent anaphora and shared words",
                            )
                    elif STRONG.search(clause[:32]):
                        link(previous_sent[-1], nid, 3, "adjacent discourse")
                cur.append(nid)
            if role == "summary":
                # Only link a summary to previous groups sharing a meaningful word.
                for group in prior_groups:
                    if _terms(raw) & set.union(*(_terms(nodes[i]) for i in group)):
                        link(group[-1], cur[0], 3, "summary marker and shared terms")
            if role == "qualifier":
                candidates = [
                    i for i in nodes if i not in cur and roles[i] == "explanation"
                ]
                if candidates:
                    overlaps = [
                        (len(_terms(raw) & _terms(nodes[i])), i) for i in candidates
                    ]
                    score, parent = max(overlaps)
                    if score:
                        link(cur[0], parent, 4, "modal qualification and shared terms")
            if (
                not groups
                or groups[-1]["paragraph"] != para
                or groups[-1]["role"] != role
                or bullet
            ):
                groups.append(dict(role=role, paragraph=para, nodes=[]))
            groups[-1]["nodes"].extend(cur)
            if role == "explanation":
                para_nodes.extend(cur)
            previous_sent = cur
        if para_nodes:
            prior_groups.append(para_nodes)
    if not (
        2 <= len(nodes) <= 64 and sentences >= 1 and any(k == 2 for _, _, k in edges)
    ):
        return None
    source_vocab = _terms(answer)
    anchors = _terms(prompt)
    if len(source_vocab & anchors) < min(2, len(anchors)):
        return None
    for nid, clause in nodes.items():
        if roles[nid] != "explanation":
            continue
        current = set(_terms(clause))
        previous = [
            (len(current & _terms(nodes[i])), i)
            for i in range(1, nid)
            if roles[i] == "explanation"
            and not any(i in g["nodes"] and nid in g["nodes"] for g in groups)
        ]
        if previous:
            count, other = max(previous)
            if count >= 2:
                link(other, nid, 3, "shared content across paragraphs")
    words = {
        w
        for w in WORD.findall(answer.casefold() + " " + prompt.casefold())
        if w not in STOP
    }
    aliases, lexicon = _wordnet(words)

    def signature(clause):
        raw = [w for w in WORD.findall(clause.casefold()) if w not in STOP]
        direct = {_stem(w) for w in raw}
        # Include at most two reciprocal aliases per observed word. Prefix preserves provenance at lookup.
        expanded = {
            "~" + _stem(a)
            for w in raw
            for a in sorted(aliases.get(w, ()))[:2]
            if _stem(a) not in direct
        }
        values = set()
        for pred in re.finditer(
            r"\b(?:looks?|appears?|seems?|becomes?|feels?|turns?|stays?)\s+(?:[a-z]+ly\s+)?([a-z]+)(?:\s+or\s+([a-z]+))?",
            clause.casefold(),
        ):
            values.update("p:" + _stem(v) for v in pred.groups() if v and v not in STOP)
        return sorted(direct) + sorted(expanded)[:36] + sorted(values)

    routing = dict(
        prompt=prompt,
        groups=groups,
        terms={i: signature(c) for i, c in nodes.items()},
        labels={i: " ".join(WORD.findall(c)[:6])[:60] for i, c in nodes.items()},
    )
    topic = sha256((POLICY + "\n" + _flat(prompt)).encode()).hexdigest()
    return dict(
        clauses=nodes,
        edges=edges,
        evidence=dict(
            topic=topic,
            policy=POLICY,
            routing=routing,
            teacher_answer=answer,
            teacher_request_id=native["id"],
            prompt=prompt,
            source_spans=spans,
            relation_observations=evidences,
            lexical_source=lexicon,
        ),
    )


def _features(record):
    slots = record["routing"]["groups"]
    direct = {}
    expanded = {}
    for n, words in record.get("terms", record["routing"].get("terms", {})).items():
        words = words.split() if isinstance(words, str) else words
        direct[int(n)] = {w for w in words if not w.startswith("~")}
        expanded[int(n)] = {w.lstrip("~") for w in words}
    group_words = [set().union(*(expanded[int(i)] for i in g["nodes"])) for g in slots]
    return slots, direct, expanded, group_words


def _request_units(prompt):
    return [
        s.strip(" ,")
        for s in re.split(
            r"[.!?;]+|[, ]+\b(?:and|but|whereas|while)\s+(?=(?:why|how|what|which|does|do|is|are|describe|explain)\b)",
            prompt,
            flags=re.I,
        )
        if s.strip(" ,")
    ]


def _grouped(slots, selected):
    paragraphs = {}
    for index, ids in selected:
        rows = paragraphs.setdefault(slots[index]["paragraph"], [])
        rows.extend(int(n) for n in ids if int(n) not in rows)
    return list(paragraphs.values())


def _comparative(word, vocabulary):
    for suffix in ("er", "est"):
        if word.endswith(suffix):
            raw = word[: -len(suffix)]
            for base in (
                raw,
                raw + "e",
                raw[:-1] if len(raw) > 2 and raw[-1] == raw[-2] else "",
            ):
                if base in vocabulary:
                    return base
    return word


def _bind_one(prompt, record):
    slots, direct, expanded, group_words = _features(record)
    if not slots or not direct:
        return None
    train = record["routing"]["prompt"]
    train_terms = _terms(train)
    vocab = set.union(*expanded.values()) | train_terms

    def normalize(words):
        # A compound evidenced in a lesson can also bind its separately written parts.
        # Both parts must be supplied by the query or its other learned vocabulary.
        for w in list(words - vocab):
            # Bind a comparative/superlative only when its base is already learned.
            normalized = _comparative(w, vocab)
            if normalized != w:
                words.remove(w)
                words.add(normalized)
                continue
            for v in vocab:
                if len(w) >= 3 and (
                    (v.startswith(w) and v[len(w) :] in words | vocab)
                    or (v.endswith(w) and v[: -len(w)] in words | vocab)
                ):
                    words.remove(w)
                    words.add(v)
                    break
        return words

    seen = normalize(_terms(prompt))
    if not seen or not seen <= vocab:
        return None
    if len(seen) < 2 and _flat(train) != _flat(prompt):
        return None
    base = [i for i, g in enumerate(slots) if g["role"] == "explanation"]
    if not base:
        return None
    same_request = _flat(train).rstrip(".?!") == _flat(prompt).rstrip(".?!")
    # The known whole-request binding selects its learned graph groups. Prose is
    # still assembled by walking the resident nodes, including after restart.
    all_view = same_request or (
        not BRIEF.search(prompt)
        and len(train_terms) >= 3
        and train_terms == seen
        and len(_request_units(prompt)) <= len(_request_units(train))
    )
    selections = []
    confidence = 0
    for unit in _request_units(prompt):
        keys = normalize(_terms(unit))
        if not keys:
            return None
        if same_request:
            continue
        if BRIEF.search(unit):
            scored = [
                i
                for i, g in enumerate(slots)
                if g["role"] == "summary"
                and len(keys & group_words[i]) >= min(2, len(keys))
            ]
            if len(scored) != 1:
                return None
            selections.append((scored[0], slots[scored[0]]["nodes"]))
            confidence += len(keys & group_words[scored[0]])
            continue
        if all_view:
            # Every requested instruction must have evidence in this topic. No unknown modifiers.
            compatible = [
                i
                for i in base
                if keys <= group_words[i]
                and _compatible_observation(unit, slots[i], expanded)
            ]
            if (
                not compatible
                and len(_request_units(prompt)) > 1
                and not re.search(r"\b(?:describe|compare|between|and)\b", unit, re.I)
            ):
                return None
            continue
        answer_words = set.union(*(group_words[i] for i in base))
        qualifier = [
            i
            for i, g in enumerate(slots)
            if g["role"] == "qualifier" and keys & (group_words[i] - answer_words)
        ]
        if qualifier:
            if (
                len(qualifier) != 1
                or not keys <= group_words[qualifier[0]] | train_terms
            ):
                return None
            selections.append((qualifier[0], slots[qualifier[0]]["nodes"]))
            confidence += len(keys & group_words[qualifier[0]])
            continue
        # Specific constraints must agree within one learned context. A comparison can
        # instead bind exclusive anchors to each context and execute just the requested facet.
        eligible = [i for i in base if keys <= group_words[i]]
        if len(eligible) == 1:
            i = eligible[0]
            # An asserted appearance/property in the question needs a compatible
            # observation in this group. Mere mention of the term as a cause is insufficient.
            if not _compatible_observation(unit, slots[i], expanded):
                return None
            selections.append((i, slots[i]["nodes"]))
            confidence += len(keys)
            continue
        if len(eligible) > 1:
            return None
        # Multiple contexts in the same unit require an explicit comparison, and a
        # distinct learned anchor for each. Never use that permission on a single assertion.
        if not re.search(
            r"\b(?:compare|comparison|between|versus|vs|and|whereas)\b", unit, re.I
        ):
            return None
        anchored = []
        for i in base:
            others = set().union(*(group_words[j] for j in base if j != i))
            if keys & (group_words[i] - others):
                anchored.append(i)
        if len(anchored) < 2 or not keys <= set.union(
            *(group_words[i] for i in anchored)
        ):
            return None
        for i in anchored:
            ids = slots[i]["nodes"]
            others = set.union(*(group_words[j] for j in anchored if j != i))
            shared = keys & group_words[i] & others
            # Choose the strongest matching observation, plus the caller's local context.
            local = keys & (group_words[i] - others)
            rank = [
                (2 * len(keys & direct[int(n)]) + len(keys & expanded[int(n)]), n)
                for n in ids
            ]
            best = max(score for score, _ in rank)
            chosen = [n for score, n in rank if score == best and score > 0]
            context = [n for n in ids if expanded[int(n)] & local]
            if not chosen or not context:
                return None
            source = context[0]
            linked = [
                int(b)
                for a, b, k in record.get("edges", [])
                if int(a) == int(source)
                and int(k) in (1, 2)
                and int(b) in ids
                and shared & expanded[int(b)]
            ]
            ordered = [n for n in ids if n == source or n in (linked or chosen)]
            selections.append((i, ordered))
            confidence += best
    if all_view:
        selections = [(i, slot["nodes"]) for i, slot in enumerate(slots)]
        confidence = len(seen)
    groups = _grouped(slots, selections)
    if not groups:
        return None
    return dict(
        topic=record["topic"],
        roots=tuple(dict.fromkeys(n for g in groups for n in g)),
        groups=groups,
        matched_terms=sorted(seen),
        score=confidence,
        policy=POLICY,
    )


def _compatible_observation(unit, group, expanded):
    q = _flat(unit).strip(" .?!")
    assertion = re.search(
        r"\b(?:looks?|appears?|seems?|feels?|turns?|stays?)\s+(?:[a-z]+ly\s+)?([a-z]+)",
        q,
    )
    if not assertion:
        assertion = re.search(
            r"\bwhy\s+(?:is|are)\s+(?:the\s+)?[a-z]+(?:\s+[a-z]+){0,2}?\s+([a-z]+)(?=\s+(?:at|near|during|in|when)\b|$)",
            q,
        )
    if not assertion:
        return True
    target = _stem(assertion[1])
    # Observation labels carry generic predicate signatures derived at admission. If the
    # lesson never described a value as a property, use the normal lexical binding.
    # Predicate markers are also in the packed term table to survive restart.
    all_pred = {
        w[2:] for values in expanded.values() for w in values if w.startswith("p:")
    }
    if not all_pred:
        return True
    if target not in all_pred:
        target = _comparative(target, all_pred)
    return any("p:" + target in expanded[int(n)] for n in group["nodes"])


def bind(prompt, catalog):
    if not is_explanation_request(prompt):
        return None
    if isinstance(catalog, dict):
        catalog = catalog.values()
    matches = []
    for record in catalog:
        match = _bind_one(prompt, record)
        if match:
            matches.append(match)
    # Two lessons fitting all requested concepts is ambiguous; let the teacher adjudicate.
    return matches[0] if len(matches) == 1 else None
