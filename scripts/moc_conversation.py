"""Short-lived speaker holdings and provenance over the ordinary verified request path."""
from collections import deque
from contextvars import ContextVar
from datetime import datetime
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4
import re

from moc_count_lesson import bind as bind_count, unit_forms

_HISTORY = ContextVar("anpm_conversation_history", default=None)
WORD = r"[a-z]{1,35}"
NUMBER = r"(?:0|[1-9][0-9]{0,8})"
DECLARATION = re.compile(rf"(?:I (?:now |also )?(?:have|hold)|I (?:start|started) with) "
                         rf"(?P<n>{NUMBER}) (?P<unit>{WORD})", re.I | re.ASCII)
QUERY = re.compile(
    rf"(?:how many(?: (?P<item>{WORD}|of them))? (?:do I (?:still |now )?have|are (?:there|left)|remain)"
    rf"(?: (?:now|left|remaining|in total|altogether))?|"
    rf"(?:what(?:'s| is) my (?:current |remaining )?(?:balance|count|total)(?: (?:of|for) (?P<balance>{WORD}))?))",
    re.I | re.ASCII)
SCOPE = re.compile(r"\b(?:if|unless|would|might|maybe|could|suppose|imagine|never|not|instead|whether|either|or)\b"
                   r"|n['’]t\b", re.I)
SPLIT = re.compile(r"\s*;\s*|[.!?]\s+(?=(?:I\b|then\b|next\b|how\b|what\b|now\b))|"
                   r"\s*,?\s*\b(?:and then|then)\s+(?=(?:I\s+)?[a-z])|"
                   r"\s+and\s+(?=(?:I\s+)?[a-z]+(?: (?:away|out|over|back))?\s+\d+\b)|"
                   r"(?:,\s*|\s+and\s+)(?=(?:how many|what is my)\b)", re.I)
LEAD = re.compile(r"^(?:(?:and then|and now|then|next|now|also)\b[, ]*|and\s+)", re.I)
PRONOUN = {"", "of them", "them", "of those", "more", "more of them", "more of those"}
OTHER_BALANCE = re.compile(
    r"\bhow many\b[^?.!;]{0,80}?\b(?:does|do|will|would) (?P<peer>(?:(?:my|your|our|the|their|a) )?[a-z]+)"
    r" (?:now |still )?(?:have|own|hold)\b", re.I)
UNCERTAIN = re.compile(r"\b(?:might|maybe|possibly|perhaps|unless|whether|either|would have)\b", re.I)
ITEM_LIMIT = "This conversation has reached its item limit. Start a new conversation for more items."
MAX_ITEMS = 16
MAX_STEPS = 8


def teacher_messages(prompt):
    """Supply bounded history solely to the foreground fallback for this exact utterance."""
    source = _HISTORY.get()
    return list(source[1]) if source and source[0] == prompt else []


def unit_key(unit):
    return unit_forms(unit.casefold())[1]


def count_phrase(count, item):
    singular, plural = unit_forms(item)
    return f"{count} {singular if count == 1 else plural}"


def transfer_item(question):
    # Direction and executable validity are decided by the shared request/teacher path.
    from moc_transfer_learning import bind
    frame = bind(question)
    if frame:
        return unit_key(frame.item)
    old = bind_count(question)
    return unit_key(old.unit) if old and old.context["domain"] == "inventory_count" else None


def verified_value(run):
    result = run.get("learned_transfer") or {}
    if result.get("verified") is True and result.get("owner") == "speaker":
        value, item = result.get("value"), result.get("unit")
        if type(value) is int and 0 <= value <= 999999999 and isinstance(item, str):
            return unit_key(item), value
    if run.get("skill") == "inventory_count":
        gate = run.get("admission") or {}
        if gate.get("decision") == "admitted" and gate.get("observations"):
            value = gate["observations"][0].get("result")
        elif gate.get("decision") == "hit":
            outputs = [s.get("details", {}).get("value") for s in run.get("stages", [])
                       if s.get("name") == "node_count_2" and s.get("status") == "ok"]
            value = outputs[0] if len(outputs) == 1 else None
        else:
            return None
        item = (run.get("bindings") or {}).get("unit")
        if type(value) is int and 0 <= value <= 999999999 and item:
            return unit_key(item), value
    return None


def clarify(item, holdings):
    if item:
        return f"How many {item} did you have before this turn?"
    if len(holdings) > 1:
        return "Which item do you mean (" + ", ".join(sorted(holdings)) + ")?"
    return "Which item do you mean, and how many did you have?"


def clean_clause(text):
    return LEAD.sub("", text.strip(" \t,;.!?")).strip()


class InventoryConversation:
    """User quantities are local to this instance. Learned graphs live in the supplied ANPM store."""

    def __init__(self):
        self._lock = RLock()
        self.reset()

    def reset(self):
        with self._lock:
            self.id = uuid4().hex
            self.turn = 0
            self._scene_run = None
            self._receipt_question = None
            self._count_question = None
            self._holdings = {}
            self._explanation_subject = None
            self._capacity_demand = None
            self._history = deque(maxlen=4)

    def scene_context(self):
        with self._lock:
            return self.id, self._scene_run

    def remember_render(self, context, folder):
        """Commit to the active chat only if its parent still matches."""
        with self._lock:
            if self.scene_context() != context:
                return False
            self._scene_run = str(folder) if folder is not None else None
            return True

    def snapshot(self):
        with self._lock:
            return {item: dict(row) for item, row in self._holdings.items()}

    def _history_for_teacher(self):
        # State and history are conversational evidence, never considered executable instructions.
        rows = []
        for _, question, answer in self._history:
            rows.extend(({"role": "user", "content": question}, {"role": "assistant", "content": answer}))
        if self._holdings and rows:
            stated = ", ".join(count_phrase(h["value"], item) for item, h in self._holdings.items())
            rows[-1]["content"] += "\nConfirmed speaker holdings after this turn: " + stated + "."
        return rows

    def _plan(self, prompt):
        from moc_transfer_learning import FORMS

        peer_query = OTHER_BALANCE.search(prompt)
        if peer_query and (self._holdings or re.search(r"\bI (?:have|own|hold) \d+", prompt, re.I)):
            peer = peer_query["peer"].casefold()
            if peer not in {"i", "we", "you"}:
                # A transfer quantity is sufficient to compute a change. A peer's total needs a separate base.
                base = re.search(r"\b" + re.escape(peer) + r" (?:already |initially )?(?:has|had|holds|owns|started with) \d+", prompt, re.I)
                if not base:
                    return None, "What did the other person have before the transfer? I only track your own holdings here."
        if UNCERTAIN.search(prompt) and self._holdings:
            associated = any(re.search(r"\b" + re.escape(word) + r"\b", prompt, re.I)
                             for item in self._holdings for word in unit_forms(item))
            if associated or re.search(r"\b(?:them|mine|my (?:balance|count|total)|how many do I have)\b", prompt, re.I):
                return None, "Did the transfer actually happen? Please clarify before I update your count."
        if SCOPE.search(prompt):
            return None, None
        # Let a self-contained transfer reach the teacher with exactly the user's words.
        direct_item = transfer_item(prompt)
        if direct_item:
            if direct_item not in self._holdings and len(self._holdings) >= MAX_ITEMS:
                return None, ITEM_LIMIT
            return [dict(kind="direct", item=direct_item, question=prompt)], None
        steps = []
        items = set(self._holdings)
        chunks = [clean_clause(s) for s in SPLIT.split(prompt) if clean_clause(s)]
        if not chunks or len(chunks) > MAX_STEPS:
            return None, None
        idx = 0
        while idx < len(chunks):
            text = chunks[idx]
            idx += 1
            # A single explicit base and its event share an item even in a multi-item conversation.
            if idx < len(chunks) and DECLARATION.fullmatch(text):
                joined = text + " and " + chunks[idx]
                if transfer_item(joined):
                    text = joined
                    idx += 1
            declare = DECLARATION.fullmatch(text)
            query = QUERY.fullmatch(text)
            if declare:
                item = unit_key(declare["unit"])
                items.add(item)
                if len(items) > MAX_ITEMS:
                    return None, ITEM_LIMIT
                steps.append(dict(kind="declare", item=item, value=int(declare["n"])))
                continue
            if query:
                word = (query["item"] or query["balance"] or "").casefold()
                if word in {"of them", "them"}:
                    word = ""
                item = unit_key(word) if word else next(iter(items)) if len(items) == 1 else None
                if not item or item not in items:
                    return None, clarify(item, items)
                steps.append(dict(kind="read", item=item))
                continue
            explicit = transfer_item(text)
            if explicit:
                steps.append(dict(kind="direct", item=explicit, question=text))
                items.add(explicit)
                if len(items) > MAX_ITEMS:
                    return None, ITEM_LIMIT
                continue
            # "Then I <event>" and clause-internal shared subjects refer to the speaker.
            action = re.sub(r"^I\s+", "", text, flags=re.I)
            match = next((m for _, form in FORMS if (m := form.fullmatch(action))), None)
            if match is None or (idx == 1 and action == text and not LEAD.match(prompt.strip())):
                return None, None
            obj = (match["second"] or "").casefold()
            if obj in PRONOUN:
                item = next(iter(items)) if len(items) == 1 else None
            else:
                item = unit_key(obj)
            if not item or item not in items:
                return None, clarify(item, items)
            # The shared binder will resolve any pronoun against this explicit base.
            if transfer_item(f"I have 17 {item} and {action}.") != item:
                return None, None
            steps.append(dict(kind="follow", item=item, action=action))
        return steps, None

    def ask(self, prompt, dispatch, *, save=True, on_event=None, attached=False):
        from moc_client import finish_request
        with self._lock:
            start = perf_counter_ns()
            self.turn += 1
            before = self.snapshot()
            work = self.snapshot()
            from moc_receipt_role_clarification import SELECTED as RECEIPT, selected_reply
            receipt_reply = selected_reply(None if attached else self._receipt_question, prompt)
            self._receipt_question = None
            pending_count = self._count_question
            self._count_question = None
            from moc_count_clarification import SELECTED, resolve_reply
            selected_rule, selected_count = resolve_reply(None if attached else pending_count,prompt)
            steps, why = (None, None) if attached or selected_rule or receipt_reply else self._plan(prompt)
            children, trace = [], []
            answers = []
            committed = False
            history_turns = []
            from moc_concept_explanation import parse, question_for
            explicit = parse(prompt) if not attached and steps is None else None
            resolved = parse(prompt, self._explanation_subject) if explicit and not explicit.subject else explicit
            question = selected_rule or prompt
            if explicit and not explicit.subject:
                if resolved and resolved.subject:
                    question = question_for(resolved.subject, resolved.facet)
                else:
                    why = "Which subject are you asking about?"
            if why:
                out = self._local(prompt, why, "clarification")
            elif steps is None:
                context = [] if attached else self._history_for_teacher()
                from moc_capacity_followup import PREVIOUS
                capacity_token = PREVIOUS.set(self._capacity_demand if not attached else None)
                receipt_token=RECEIPT.set(receipt_reply)
                selection_token=SELECTED.set(selected_count)
                token = _HISTORY.set((question, context))
                try:
                    out = dispatch(question)
                finally:
                    _HISTORY.reset(token)
                    SELECTED.reset(selection_token)
                    RECEIPT.reset(receipt_token)
                    PREVIOUS.reset(capacity_token)
                if out.get("native") and context:
                    history_turns = [t for t, _, _ in self._history]
                trace.append(dict(kind="ordinary", question=prompt, route=out.get("route")))
            else:
                for i, step in enumerate(steps):
                    kind, item = step["kind"], step["item"]
                    old = work.get(item)
                    row = dict(kind=kind, item=item, step=i+1)
                    if kind in ("read", "follow") and old:
                        row.update(previous=old["value"], source_turn=old["turn"], source_step=old["step"])
                    if kind == "declare":
                        value = step["value"]
                        response = f"You have {count_phrase(value, item)}."
                        row["source"] = "user declaration"
                    elif kind == "read":
                        value = old["value"]
                        response = f"You have {count_phrase(value, item)}."
                        row["source"] = "verified conversation state"
                    else:
                        q = step.get("question") or f"I have {count_phrase(old['value'], item)} and {step['action']}."
                        if kind == "direct" and len(steps) > 1 and not QUERY.search(q):
                            # A detached statement still needs an explicit output when routed to the teacher.
                            q = q.rstrip(".!? ") + f". How many {item} do I have now?"
                        sub = dispatch(q)
                        children.append(sub)
                        checked = verified_value(sub)
                        lesson = sub.get("learned_transfer") or {}
                        bound = sub.get("bindings") or {}
                        row.update(question=q, route=sub.get("route"), request_id=sub.get("id"),
                                   program=sub.get("program") or lesson.get("program") or [],
                                   contract=(sub.get("admission") or {}).get("contract") or lesson.get("contract"))
                        if "initial" in bound and "change" in bound:
                            row["operands"] = [bound["initial"], bound["change"]]
                        if lesson.get("operation"):
                            row["operation"] = lesson["operation"]
                        response = sub.get("answer") or sub.get("reason")
                        if not checked or checked[0] != item:
                            trace.append({**row, "verified":False})
                            if len(steps) == 1:
                                out = dict(sub)
                            else:
                                touched = {step["item"] for step in steps if step["kind"] != "read"}
                                independent = list(dict.fromkeys(step["item"] for step in steps
                                    if step["kind"] == "read" and step["item"] in before and step["item"] not in touched))
                                known = ""
                                if independent:
                                    known = "You have " + " and ".join(count_phrase(before[k]["value"],k)
                                                                         for k in independent) + ". "
                                    trace.extend(dict(kind="read",item=k,value=before[k]["value"],
                                                      source="verified conversation state",source_turn=before[k]["turn"])
                                                 for k in independent)
                                out = self._aggregate(prompt, children,
                                    known + f"The transfer in step {i+1} could not be verified. No balances were updated.",
                                    complete=False)
                            break
                        value = checked[1]
                        row["source"] = "verified transfer"
                    row.update(value=value, verified=True)
                    trace.append(row)
                    if kind != "read":
                        work[item] = dict(value=value, turn=self.turn, step=i+1)
                    if response:
                        answers.append(response)
                else:
                    if len(steps) == 1 and children:
                        out = dict(children[0])
                    elif children:
                        # Each state transition is inspectable; the last value per requested item is the answer.
                        items = list(dict.fromkeys(s["item"] for s in steps))
                        summary = "You have " + " and ".join(count_phrase(work[k]["value"],k) for k in items) + "."
                        out = self._aggregate(prompt, children, summary)
                    else:
                        out = self._local(prompt, " ".join(answers), "read" if all(s["kind"]=="read" for s in steps) else "declare")
                    self._holdings = work
                    committed = work != before
            self._receipt_question = out.get("purchase_clarification_pending")
            binding = out.get("clarification_binding") or {}
            if out.get("variant") == "learned_count_clarification" and binding.get("rule") in ("order","reuse","distinct_classes","position_correspondence"):
                self._count_question = (question,dict(binding))
            elif selected_rule and not out.get("answer"):
                self._count_question = pending_count
            from moc_capacity_followup import observed
            self._capacity_demand = observed(out, self.turn)
            concept = out.get("concept_explanation") or {}
            previous_subject = self._explanation_subject
            if concept.get("subject") and concept.get("scope") in ("local", "promoted"):
                self._explanation_subject = concept["subject"]
            elif not why:
                self._explanation_subject = None
            out["prompt"] = prompt
            out["conversation"] = dict(id=self.id, turn=self.turn, before=before, after=self.snapshot(),
                                        committed=committed, steps=trace, clarification=why,
                                        prior_turns_sent_to_teacher=history_turns,
                                        explanation_subject=self._explanation_subject)
            if question != prompt:
                out["conversation"].update(resolved_question=question, referenced_subject=previous_subject)
            event = dict(name="conversation", label="Resolve conversation context", status="abstain" if why else "ok",
                         details=out["conversation"], elapsed_us=(perf_counter_ns()-start)/1000)
            out.setdefault("stages", []).append(event)
            if on_event:
                on_event(dict(kind="stage",stage=event))
            if out.get("answer"):
                self._history.append((self.turn, prompt[:280], out["answer"][:280]))
            return finish_request(out, start, save)

    def _local(self, prompt, answer, kind):
        measure = {"clarification":"Conversation clarification", "declare":"Record conversation input",
                   "read":"Read conversation state"}
        return dict(id=uuid4().hex, created_at=datetime.now().astimezone().isoformat(timespec="milliseconds"),
                    prompt=prompt, route="moc", route_kind="anpm_clarification" if kind=="clarification" else "anpm_only",
                    execution_route=measure[kind], variant="inventory_conversation", accepted=True, answer=answer,
                    graph={"primitives":{}}, bindings={}, stages=[], program=[], prompt_rows=0, decode_rows=0,
                    admission={"decision":kind}, foreground_teacher_calls=[])

    def _aggregate(self, prompt, children, answer, complete=True):
        out = self._local(prompt, answer, "read")
        local = any(c.get("route")=="moc" for c in children)
        remotes = [c for c in children if c.get("route") in ("inkling", "teacher", "hybrid", "error")]
        remote = bool(remotes)
        if remote:
            provider = next((c["teacher_provider"] for c in remotes if c.get("teacher_provider")), None)
            if provider:
                out["teacher_provider"] = provider
        route = "hybrid" if local and remote else remotes[0]["route"] if remote else "moc"
        out.update(route=route,
                   route_kind="hybrid_subtasks" if remote else "anpm_only",
                   execution_route="Conversation · ANPM and teacher" if local and remote else
                                   "Conversation · teacher" if remote else "Conversation · ANPM",
                   accepted=complete, admission={"decision":"composed" if complete else "withheld"},
                   conversation_subtasks=children)
        for key in ("prompt_rows","decode_rows"):
            counts = [c.get(key) for c in children]
            out[key] = sum(counts) if all(type(n) is int for n in counts) else None
        qs = [c["qualification"] for c in children if c.get("qualification")]
        if qs:
            out["qualification"] = {k:sum((q.get(k) or 0) for q in qs)
                                    for k in ("elapsed_ms","teacher_calls","prompt_positions","decode_positions")}
        out["foreground_teacher_calls"] = [call for c in children for call in c.get("foreground_teacher_calls",[])]
        for i, child in enumerate(children,1):
            for stage in child.get("stages",[]):
                out["stages"].append({**stage,"details":{**(stage.get("details") or {}),"subtask":i}})
        return out
