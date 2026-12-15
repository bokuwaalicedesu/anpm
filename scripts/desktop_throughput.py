"""Native request throughput, measured at the engine and at the visible-answer boundary."""
from collections import deque
import math
from queue import Empty, Queue
from threading import Thread
import tkinter as tk

from desktop_style import DARK, label


def milliseconds(run):
    return run.get("elapsed_ms") if run.get("elapsed_ms") is not None else run.get("wall_ms")


def foreground_calls(run):
    """Current receipts are authoritative. Older mixed requests require timings for every call."""
    if "foreground_teacher_calls" in run:
        return [c.get("engine_timings") for c in run["foreground_teacher_calls"]]
    clauses = [c for c in run.get("subtasks", []) if c.get("answered_by") == "inkling"]
    if clauses:
        return [c.get("engine_timings") for c in clauses]
    native = run.get("native") or {}
    timing = native.get("engine_timings") or run.get("engine_timings")
    if timing:
        return [timing]
    legacy = [(s.get("details") or {}).get("llama_cpp_timings")
              for s in run.get("stages", []) if s.get("name") == "native" and (s.get("details") or {}).get("llama_cpp_timings")]
    return legacy


def throughput(rows, phase):
    """Pool native phase durations. The first sample comes from prompt logits."""
    if not rows:
        return None
    steps = 0.0
    total_ms = 0.0
    for row in rows:
        if not row:
            return None
        rate = row.get(phase + "_per_second")
        elapsed = row.get(phase + "_ms")
        n = row.get(phase + "_n")
        valid_rate = isinstance(rate, (float, int)) and math.isfinite(rate) and rate >= 0
        valid_ms = isinstance(elapsed, (float, int)) and math.isfinite(elapsed) and elapsed >= 0
        count = max(n - (phase == "predicted"), 0) if isinstance(n, int) and n >= 0 else None
        if count == 0:
            total_ms += elapsed if valid_ms else 0
            continue
        if valid_rate and len(rows) == 1:
            return rate
        if valid_ms and elapsed > 0 and valid_rate:
            steps += rate * elapsed / 1000
        elif count is not None and valid_ms and elapsed > 0:
            steps += count
        elif count is not None and valid_rate and rate > 0:
            steps += count
            elapsed = 1000 * count / rate
        else:
            return None
        total_ms += elapsed
    return 1000 * steps / total_ms if total_ms else 0.0


def engine_labels(run):
    calls = foreground_calls(run)
    if not calls and (run.get("route") == "moc" and run.get("prompt_rows") == 0 and run.get("decode_rows") == 0
                      or "foreground_teacher_calls" in run and not run["foreground_teacher_calls"]):
        return ("Inkling decode · no model call", "Prefill · no model call")
    provider = run.get("teacher_provider") or "Inkling 2 Mini"
    decoder = "Inkling decode" if provider == "Inkling 2 Mini" else provider + " decode"
    labels = []
    for phase, title in (("predicted", decoder), ("prompt", "Prefill")):
        rate = throughput(calls, phase)
        labels.append(f"{title} · {rate:,.1f} tok/s" if rate is not None else f"{title} · timing unavailable")
    return tuple(labels)


class ThroughputMeter:
    def __init__(self, parent, count=None):
        self.frame = tk.Frame(parent, bg=DARK, padx=12, pady=5)
        self.title = label(self.frame, "Tokens per second", bg=DARK, color="white", size=11, bold=True)
        self.answer = label(self.frame, bg=DARK, color="white", size=10, bold=True)
        self.decode = label(self.frame, bg=DARK, color="#dce9ff", size=10, bold=True)
        self.prefill = label(self.frame, bg=DARK, color="#d1e3d9", size=10)
        self.title.grid(row=0, column=0, sticky="w", padx=(0, 20))
        for i, component in enumerate((self.answer, self.decode, self.prefill), start=1):
            component.grid(row=0, column=i, sticky="w", padx=(0, 12))
        self.frame.bind("<Configure>", self.reflow)
        self.count = count or self.count_answer
        self.result = Queue()
        self.worker = None
        self.key = self.desired = self.timer = None
        self.cache = {}
        self.samples = deque(maxlen=32)
        self.request_id = None
        self.closed = False
        self.frame.bind("<Destroy>", lambda e: self.close() if e.widget == self.frame else None)

    def reflow(self, event):
        if event.widget != self.frame:
            return
        # Reserve the heading's own line on smaller windows. Value changes never
        # move the meter or obscure the last rate while the model is running.
        compact = event.width < 1010
        self.title.grid_configure(columnspan=3 if compact else 1)
        for i, component in enumerate((self.answer, self.decode, self.prefill)):
            component.grid_configure(row=1 if compact else 0, column=i if compact else i+1)

    @staticmethod
    def count_answer(answer, ms):
        from moc_output_tokens import answer_equivalent
        return answer_equivalent(answer, ms)

    def reset(self):
        self.key = self.desired = self.request_id = None
        self.samples.clear()
        self.answer.configure(text="Visible answer / wall · — tok/s")
        self.decode.configure(text="Inkling decode · — tok/s")
        self.prefill.configure(text="Prefill · — tok/s")

    def close(self):
        self.closed = True
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
            self.timer = None

    def present(self, run, live=False):
        if not run:
            self.reset()
            return
        if live:
            self.key = self.desired = None
            self.answer.configure(text="Visible answer / wall · awaiting final text")
            self.show_live_rate()
            self.prefill.configure(text="Prefill · awaiting engine timing")
            return
        decode, prefill = engine_labels(run)
        self.decode.configure(text=decode)
        self.prefill.configure(text=prefill)
        answer = run.get("answer")
        ms = milliseconds(run)
        self.key = (answer, ms) if isinstance(answer, str) and answer and isinstance(ms, (float,int)) and ms > 0 else None
        if self.key is None:
            self.desired = None
            self.answer.configure(text="Visible answer / wall · unavailable")
        elif self.key in self.cache:
            self.desired = None
            self.render_answer(self.cache[self.key])
        else:
            self.desired = self.key
            self.answer.configure(text="Visible answer / wall · counting tokens…")
            self.queue_count()

    def queue_count(self):
        if self.closed or self.worker is not None or self.desired is None:
            return
        key = self.desired
        self.desired = None
        result_queue, counter = self.result, self.count
        def work():
            try:
                result = counter(*key)
            except Exception as exc:
                result = {"tokens": None, "rate": None, "error": str(exc)}
            result_queue.put((key, result))
        self.worker = Thread(target=work, daemon=True, name="anpm-answer-token-count")
        self.worker.start()
        self.timer = self.frame.after(40, self.check_count)

    def check_count(self):
        self.timer = None
        try:
            key, result = self.result.get_nowait()
        except Empty:
            self.timer = self.frame.after(40, self.check_count)
            return
        self.worker = None
        if result.get("rate") is not None:
            self.cache[key] = result
            if len(self.cache) > 16:
                self.cache.pop(next(iter(self.cache)))
        if key == self.key:
            self.render_answer(result)
            self.desired = None
        self.queue_count()

    def render_answer(self, result):
        rate = result.get("rate")
        tokens = result.get("tokens")
        self.answer.configure(text=f"Visible answer / wall · {rate:,.1f} tok/s ({tokens} tokens)" if rate is not None else "Visible answer / wall · count unavailable")

    def event(self, event, visible):
        if event.get("route") != "inkling" or not event.get("request_id"):
            return
        request_id = event["request_id"]
        if request_id != self.request_id:
            self.request_id = request_id
            self.samples.clear()
        if event.get("kind") != "token":
            return
        index, ts = event.get("index"), event.get("monotonic_us")
        if not isinstance(index, int) or not isinstance(ts, (float,int)):
            return
        if self.samples and (index <= self.samples[-1][0] or ts <= self.samples[-1][1]):
            return
        self.samples.append((index, ts))
        if visible:
            self.show_live_rate()

    def show_live_rate(self):
        if len(self.samples) < 2:
            self.decode.configure(text="Inkling decode · awaiting tokens")
        else:
            index, ts = self.samples[-1]
            start, first = self.samples[0]
            rate = (index-start)*1_000_000/(ts-first)
            self.decode.configure(text=f"Inkling decode · {rate:,.1f} tok/s live")
