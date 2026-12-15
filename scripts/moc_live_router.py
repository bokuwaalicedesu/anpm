"""Training and inference for the desktop calendar router (backed by C++20 libanpm_domains_core.so)."""
import argparse
import ctypes as C
import datetime as dt
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from moc_core import CalendarMoC, training_rows
from moc_native_domains_core import lib as _core_lib, raise_core, take_json as _core_take_json, take_string as _core_take_string
from moc_task_router import MAX_REQUEST_CHARS

BANK = Path(__file__).resolve().parents[1] / "benchmarks/moc-calendar-bank-v2.json"
SCHEMA = "anpm.calendar.live.v2"
TODAY_EXAMPLES = (
    "What day is today?",
    "What day is it today?",
    "What is today's date?",
    "What is the date today?",
    "Tell me today's date.",
    "Which day is today?",
)


def default_calendar_request(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = _core_lib().anpm_live_router_default_request(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return _core_take_string(out) if rc == 1 else None


def use_default_format(prompt):
    return default_calendar_request(prompt) is not None


def wire(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")


def train():
    rows = training_rows()
    for i, question in enumerate(TODAY_EXAMPLES):
        rows.append(
            {
                "id": f"live-today-{i+1:02d}",
                "text": question,
                "domain": "calendar",
                "reference": "today",
                "format": "weekday_iso",
                "reference_span": "today",
                "format_span": "weekday and ISO date",
                "observed_program": ["local_date", "weekday_iso"],
            }
        )
    return {
        "schema": SCHEMA,
        "implicit_today_format": "weekday_iso",
        "bank": CalendarMoC(training_data=rows).artifact(),
    }


class LiveCalendarRouter(CalendarMoC):
    max_prompt_chars = MAX_REQUEST_CHARS

    def run(self, prompt, instant, *, default_zone="Asia/Tokyo", variant="compose", on_event=None):
        if variant == "compose":
            ref_iso = instant.isoformat() if isinstance(instant, dt.datetime) else (str(instant) if instant else None)
            out = C.c_void_p()
            rc = _core_lib().anpm_live_router_bind(
                prompt.encode("utf-8"),
                ref_iso.encode("utf-8") if ref_iso else None,
                default_zone.encode("utf-8") if default_zone else None,
                C.byref(out),
            )
            if rc < 0:
                raise_core(ValueError)
            res = _core_take_json(out)
            if on_event:
                for st in res.get("stages", ()):
                    on_event(st)
            return res
        resolved = default_calendar_request(prompt)
        if resolved is None:
            return super().run(prompt, instant, default_zone=default_zone, variant=variant, on_event=on_event)

        def publish(stage):
            if stage["name"] == "normalize":
                stage["details"].update(
                    source=prompt,
                    effective_prompt=resolved,
                    format_source="desktop default for a plain relative-day question",
                )
            if on_event:
                on_event(stage)

        return super().run(resolved, instant, default_zone=default_zone, variant=variant, on_event=publish)


@lru_cache(maxsize=1)
def load_live_router():
    artifact = json.loads(BANK.read_bytes())
    if artifact.get("schema") != SCHEMA or artifact.get("implicit_today_format") != "weekday_iso":
        raise ValueError("Incompatible desktop calendar router")
    router = LiveCalendarRouter.from_artifact(artifact["bank"])
    fp_out = C.c_void_p()
    if _core_lib().anpm_live_router_fingerprint(C.byref(fp_out)) == 1:
        router.fingerprint = _core_take_string(fp_out)
    else:
        router.fingerprint = hashlib.sha256(wire(artifact)).hexdigest()
    return router


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild the desktop router from labelled examples.")
    parser.add_argument("--train", type=Path, required=True, metavar="OUTPUT")
    args = parser.parse_args()
    args.train.write_bytes(wire(train()))
