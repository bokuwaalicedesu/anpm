"""Separate observed output emission, engine time, and whole-answer throughput."""
import gc
import os
from pathlib import Path
import sys
import threading
import time
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from desktop_throughput import engine_labels, ThroughputMeter


class EngineTimings(unittest.TestCase):
    def test_aggregate_foreground_teacher_calls_and_ignore_probe(self):
        rows = [dict(engine_timings=dict(predicted_n=2,predicted_ms=10,prompt_n=2,prompt_ms=1)),
                dict(engine_timings=dict(predicted_n=8,predicted_ms=990,prompt_n=8,prompt_ms=19))]
        run = dict(foreground_teacher_calls=rows, engine_timings={"predicted_per_second":9999},
                   probe={"engine_timings":{"predicted_n":1000,"predicted_ms":1}})
        self.assertEqual(engine_labels(run), ("Inkling decode · 8.0 tok/s", "Prefill · 500.0 tok/s"))
        rows.append(dict(engine_timings=None))
        self.assertTrue(all("unavailable" in s for s in engine_labels(run)))
        self.assertIn("no model call",engine_labels({"foreground_teacher_calls":[]})[0])
        self.assertIn("unavailable",engine_labels({"route":"inkling", "decode_rows":40, "wall_ms":900})[0])

    def test_first_sample_uses_prompt_logits_and_aggregates_native_rates(self):
        one = dict(engine_timings=dict(predicted_n=1,predicted_ms=0,predicted_per_second=0))
        self.assertIn("0.0 tok/s",engine_labels(dict(foreground_teacher_calls=[one]))[0])
        run = dict(foreground_teacher_calls=[{"engine_timings": {"predicted_ms":25, "predicted_per_second":40}},
                                             {"engine_timings": {"predicted_ms":75, "predicted_per_second":80}}])
        self.assertIn("70.0 tok/s",engine_labels(run)[0])

    def test_legacy_and_multiple_clauses_missing_time(self):
        x = dict(engine_timings=dict(predicted_per_second=41.25,prompt_n=2,prompt_ms=20))
        self.assertIn("41.2",engine_labels(dict(native=x))[0])
        self.assertIn("unavailable",engine_labels(dict(native=x,subtasks=[
            dict(answered_by="inkling", **x),dict(answered_by="inkling")]))[0])


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires a native display")
class RateWindow(unittest.TestCase):
    def test_real_time_rate_uses_timestamps_and_late_counts_do_not_replace_current_answer(self):
        root=tk.Tk()
        gate=threading.Event()
        ids=[]
        def count(answer, ms):
            ids.append(threading.get_ident())
            if answer=="old":
                gate.wait(1)
            return dict(tokens=len(answer),rate=1000*len(answer)/ms,error=None)
        meter=ThroughputMeter(root,count)
        try:
            meter.present({"stages":[]},True)
            def token(key,i,ts):
                meter.event(dict(kind="token",route="inkling",request_id=key,index=i,monotonic_us=ts),True)
            token("one",0,1000000); token("one",1,1020000); token("one",2,1050000)
            self.assertIn("40.0 tok/s live",meter.decode["text"])
            token("later",0,9000000)
            self.assertNotIn("40.0",meter.decode["text"])
            meter.present(dict(answer="old",elapsed_ms=100,foreground_teacher_calls=[]))
            meter.present(dict(answer="newer",elapsed_ms=25,foreground_teacher_calls=[]))
            gate.set()
            for _ in range(150):
                root.update()
                if "200.0 tok/s" in meter.answer["text"]:
                    break
                time.sleep(.005)
            self.assertIn("200.0 tok/s (5 tokens)",meter.answer["text"])
            self.assertNotIn(threading.get_ident(),ids)
            self.assertIn("no model call",meter.decode["text"])
            meter.present(None)
            self.assertIn("— tok/s", meter.answer["text"])
        finally:
            gate.set()
            meter.close()
            root.destroy()
            gc.collect()
