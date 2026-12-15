"""Training and inference for the desktop calendar router, independent of admissions."""

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from moc_task_router import MAX_REQUEST_CHARS
from moc_core import CalendarMoC, OFFSETS, ZONE_RE, normalize_text, training_rows


BANK = Path(__file__).resolve().parents[1] / "benchmarks/moc-calendar-bank-v2.json"
SCHEMA = "anpm.calendar.live.v2"
# The desktop supplies a default output format for these ordinary calendar questions.
# Require a whole request so quoted text, extra instructions and negation keep their meaning.
RELATIVE = "(?:" + "|".join(re.escape(ref) for ref in OFFSETS if ref != "explicit") + ")"
RELATIVE_WORD = re.compile(rf"\b{RELATIVE}\b")
DAY_QUESTION = re.compile(
    rf"(?:what day(?: of the week)? is (?:it )?{RELATIVE}|which day is {RELATIVE}|"
    rf"what day(?: of the week)? (?:will it be tomorrow|was it yesterday)|"
    rf"what (?:is|s) {RELATIVE} s date|what is the date {RELATIVE}|tell me {RELATIVE} s date)"
    r"(?: in zone)?"
)
TODAY_EXAMPLES = (
    "What day is today?", "What day is it today?", "What is today's date?",
    "What is the date today?", "Tell me today's date.", "Which day is today?",
)


def default_calendar_request(prompt):
    if not isinstance(prompt, str) or len(prompt) > MAX_REQUEST_CHARS:
        return None
    # Only the supported presentation default is implicit. Preserve the actual zone,
    # and reject surrounding instructions or quoted/punctuated fragments.
    text = prompt.strip().replace("’", "'")
    if not re.fullmatch(r"[A-Za-z](?:[A-Za-z /_\-]|(?<=[A-Za-z])'(?=[A-Za-z]))*[?.]?", text):
        return None
    normalized = normalize_text(text)
    refs = RELATIVE_WORD.findall(normalized)
    if len(refs) != 1 or not DAY_QUESTION.fullmatch(normalized):
        return None
    zone = ZONE_RE.search(text)
    if normalized.endswith(" in zone") != bool(zone):
        return None
    suffix = f" in {zone.group()}" if zone else ""
    return f"Give me the weekday and ISO date for {refs[0]}{suffix}."


def use_default_format(prompt):
    return default_calendar_request(prompt) is not None


def wire(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")


def train():
    rows = training_rows()
    for i, question in enumerate(TODAY_EXAMPLES):
        rows.append({"id": f"live-today-{i+1:02d}", "text": question,
                     "domain": "calendar", "reference": "today", "format": "weekday_iso",
                     "reference_span": "today", "format_span": "weekday and ISO date",
                     "observed_program": ["local_date", "weekday_iso"]})
    return {"schema": SCHEMA, "implicit_today_format": "weekday_iso",
            "bank": CalendarMoC(training_data=rows).artifact()}


class LiveCalendarRouter(CalendarMoC):
    max_prompt_chars = MAX_REQUEST_CHARS

    def run(self, prompt, instant, *, default_zone="Asia/Tokyo", variant="compose", on_event=None):
        resolved = default_calendar_request(prompt)
        if resolved is None:
            return super().run(prompt, instant, default_zone=default_zone, variant=variant, on_event=on_event)
        # The original utterance and its supplied presentation default both remain in the trace.
        def publish(stage):
            if stage["name"] == "normalize":
                stage["details"].update(source=prompt, effective_prompt=resolved,
                                        format_source="desktop default for a plain relative-day question")
            if on_event:
                on_event(stage)
        return super().run(resolved, instant, default_zone=default_zone, variant=variant, on_event=publish)


@lru_cache(maxsize=1)
def load_live_router():
    artifact = json.loads(BANK.read_bytes())
    if artifact.get("schema") != SCHEMA or artifact.get("implicit_today_format") != "weekday_iso":
        raise ValueError("Incompatible desktop calendar router")
    router = LiveCalendarRouter.from_artifact(artifact["bank"])
    router.fingerprint = hashlib.sha256(wire(artifact)).hexdigest()
    return router


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild the desktop router from labelled examples.")
    parser.add_argument("--train", type=Path, required=True, metavar="OUTPUT")
    args = parser.parse_args()
    args.train.write_bytes(wire(train()))
