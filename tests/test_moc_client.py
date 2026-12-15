"""Boundary checks for the desktop's MoC/native client using the real frozen graph."""
import datetime as dt
import os
from pathlib import Path
import sys
import tempfile
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_client

UTC = dt.timezone.utc
INSTANT = dt.datetime(2026, 12, 31, 15, 30, tzinfo=UTC)
QUERY = "Give me tomorrow’s weekday and ISO date in Tokyo."


class FixedDateTime(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        fixed = cls.fromtimestamp(INSTANT.timestamp(), UTC)
        return fixed.astimezone(tz) if tz is not None else fixed.astimezone().replace(tzinfo=None)


class MoCClientTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "history" / "moc.jsonl"
        self.db = Path(temp.name) / "admissions.sqlite3"
        self.enterContext(patch.dict(os.environ, {"ANPM_MOC_HISTORY": str(self.file),
                                                  "ANPM_MOC_ADMISSIONS": str(self.db)}))

    @staticmethod
    def teacher(text, *, answer="Saturday, 2027-01-02", finish="eos"):
        return {"id": "native-teacher", "rendered_prompt": text, "finish_reason": finish,
                "answer": answer, "engine_timings": {}, "route": "inkling",
                "prompt_rows": 42, "decode_rows": 10}

    def test_first_live_request_trains_procedure_then_new_city_reads_fresh_clock(self):
        local_dt = SimpleNamespace(datetime=FixedDateTime, timezone=dt.timezone)
        with patch.object(moc_client,"dt",local_dt), patch.object(
                moc_client,"ask",side_effect=lambda prompt, **opts:
                self.teacher(opts["messages"][0]["content"])) as inf:
            first = moc_client.ask_moc(QUERY)
            self.assertEqual(first["clock_source"], "live")
            self.assertEqual(inf.call_count, 1)
            policy = inf.call_args.kwargs["messages"][0]["content"]
            self.assertIn("Friday, 2027-01-01", policy)
            self.assertNotIn("2027-01-02", policy)
            self.assertEqual((first["admission"]["decision"],first["route"]), ("admitted", "inkling"))
            self.assertEqual(first["program"], [])
            self.assertEqual(first["candidate_program"], ["local_date", "shift_days", "weekday_iso"])
            stages = [s["name"] for s in first["stages"]]
            self.assertLess(stages.index("native"), stages.index("plan"))
            self.assertLess(stages.index("plan"), stages.index("local_date"))
            self.assertEqual(len(first["admission"]["changed_inputs"]), 2)
            # A second process reloads the persisted procedure. The planner must remain idle on a hit.
            moc_client._engine.cache_clear()
            with patch.object(moc_client, "_compose", side_effect=AssertionError("unnecessary replanning")):
                second = moc_client.ask_moc(QUERY.replace("Tokyo", "Los Angeles"), instant=INSTANT.isoformat())
                third = moc_client.ask_moc(QUERY, instant=(INSTANT+dt.timedelta(days=1)).isoformat())
        self.assertEqual(inf.call_count, 1)
        self.assertEqual((second["admission"]["decision"], second["route"], second["answer"]),
                         ("hit", "moc", "Friday, 2027-01-01"))
        self.assertEqual(third["answer"], "Sunday, 2027-01-03")
        self.assertEqual(self.file.read_text().count("\n"), 3)
        self.assertEqual(moc_client.load_moc_runs(), [first, second, third])

    def test_normalize_offset_and_graph_events_without_saving(self):
        events = []
        with patch.object(moc_client,"ask",side_effect=lambda prompt, **opts:
                          self.teacher(opts["messages"][0]["content"])) as inf:
            moc_client.ask_moc(QUERY, instant=INSTANT, save=False)
            run = moc_client.ask_moc(QUERY, instant="2027-01-01T00:30:00+09:00",
                                     on_event=events.append, save=False)
        self.assertEqual(inf.call_count, 1)
        self.assertEqual((run["clock_source"],run["instant"]),("fixture",INSTANT.isoformat()))
        self.assertEqual((run["prompt_rows"],run["decode_rows"],run["route"]),(0,0,"moc"))
        self.assertEqual([e["stage"] for e in events],run["stages"])
        self.assertEqual(run["stages"][-1]["status"],"skipped")
        self.assertFalse(self.file.exists())

    def test_truncation_and_wrong_teacher_answer_never_admit(self):
        for finish, answer in (("limit","Saturday, 2027-01-02"), ("eos","Friday, 2027-01-01")):
            with patch.object(moc_client,"ask",side_effect=lambda prompt, **opts:
                              self.teacher(opts["messages"][0]["content"], answer=answer, finish=finish)):
                run = moc_client.ask_moc(QUERY, instant=INSTANT, save=False)
            self.assertEqual(run["route"], "inkling")
            self.assertEqual(run["answer"], answer)
            self.assertEqual(run["admission"]["decision"], "rejected")
            self.assertEqual(run["program"], [])
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM procedures").fetchone()[0], 0)

    def test_overlapping_first_requests_only_publish_one_validated_program(self):
        both_cold = Barrier(2)
        def teacher(prompt, **opts):
            both_cold.wait(timeout=4)
            return self.teacher(opts["messages"][0]["content"])
        with patch.object(moc_client,"ask",side_effect=teacher), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(moc_client.ask_moc, QUERY, instant=INSTANT, save=False) for _ in range(2)]
            rows = [future.result() for future in futures]
        self.assertEqual([r["admission"]["decision"] for r in rows], ["admitted", "admitted"])
        self.assertEqual([r["route"] for r in rows], ["inkling", "inkling"])
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM procedures").fetchone()[0], 1)

    def test_plain_day_acquires_semantic_context_without_warming_tomorrow(self):
        def acquire(prompt, **opts):
            return self.teacher(opts["messages"][0]["content"],
                                answer="Friday, 2027-01-01" if prompt == "what day is today" else "Saturday, 2027-01-02")
        with patch.object(moc_client, "ask", side_effect=acquire) as native:
            first = moc_client.ask_moc("what day is today", instant=INSTANT, save=False)
            same_context = moc_client.ask_moc("What is the date today?", instant=INSTANT, save=False)
            distinct = moc_client.ask_moc(QUERY, instant=INSTANT, save=False)
        self.assertEqual(native.call_count, 2)
        self.assertEqual([r["admission"]["decision"] for r in (first, same_context, distinct)],
                         ["admitted", "hit", "admitted"])
        self.assertEqual(same_context["answer"], "Friday, 2027-01-01")

    def test_validation_checks_changed_inputs_before_publication(self):
        from moc_admission import execute
        def misleading(program, bindings, instant, observe=None):
            if instant.year == 2028:
                return "bad leap result"
            return execute(program, bindings, instant, observe)
        with patch("moc_admission.execute", side_effect=misleading), patch.object(
                moc_client, "ask", side_effect=lambda prompt, **opts: self.teacher(opts["messages"][0]["content"])):
            run = moc_client.ask_moc(QUERY, instant=INSTANT, save=False)
        self.assertEqual((run["route"], run["admission"]["decision"]), ("inkling", "rejected"))
        self.assertIn("changed date or timezone", run["admission"]["reason"])

    def test_native_control_preserves_supplied_clock_budget_and_user_text(self):
        prompt = "What does the word tomorrow mean?"
        def fake_ask(text, **opts):
            self.assertEqual(text,prompt)
            self.assertEqual(opts["mode"],"control")
            self.assertEqual(opts["max_tokens"],17)
            self.assertTrue(opts["fit_context"])
            self.assertEqual(opts["chat_kwargs"],{"anpm_clock_supplied":True})
            system,user = opts["messages"]
            self.assertEqual(user,{"role":"user","content":prompt})
            self.assertTrue(system["content"].startswith("The reference instant for this request is "))
            self.assertIn(INSTANT.isoformat(),system["content"])
            self.assertIn("America/Los_Angeles",system["content"])
            return {"rendered_prompt":system["content"],"finish_reason":"limit"}
        with patch.object(moc_client,"ask",side_effect=fake_ask):
            run=moc_client.native_control(prompt, INSTANT, default_zone="America/Los_Angeles", max_tokens=17)
        self.assertEqual(run["finish_reason"],"limit")

    def test_gate_abstention_uses_native_counts_and_persists_limit(self):
        events = []
        def fake_ask(prompt, **opts):
            opts["on_event"]({"kind":"route","route":"inkling"})
            return {"id":"native-ref", "rendered_prompt":opts["messages"][0]["content"],
                    "answer":"partial", "finish_reason":"limit", "engine_timings":{"predicted_n":5},
                    "prompt_rows":37, "decode_rows":4}
        with patch.object(moc_client,"ask",side_effect=fake_ask) as fallback:
            run=moc_client.ask_moc("What day was my meeting?", instant=INSTANT, on_event=events.append)
        self.assertEqual(fallback.call_count,1)
        self.assertFalse(run["accepted"])
        self.assertEqual((run["route"], run["prompt_rows"], run["decode_rows"]),("inkling",37,4))
        self.assertIn({"kind":"route","route":"inkling"},events)
        self.assertEqual(run["stages"][-1]["details"]["stop"],"limit")
        self.assertEqual(run["stages"][-1]["details"]["clock_policy"],"reference_instant")
        self.assertIsNone(fallback.call_args.kwargs["max_tokens"])
        self.assertEqual(run["native"]["id"],"native-ref")
        self.assertEqual(moc_client.load_moc_runs(),[run])

    def test_live_fallback_uses_the_selected_zones_calendar_date(self):
        local_dt = SimpleNamespace(datetime=FixedDateTime, timezone=dt.timezone)
        def fake_ask(prompt, **opts):
            system = opts["messages"][0]["content"]
            self.assertEqual(system, "Current local calendar date in Asia/Tokyo: Friday, 2027-01-01. "
                             "Current instant: 2026-12-31T15:30:00+00:00. Use the requested timezone if specified.")
            self.assertIsNone(opts["max_tokens"])
            return {"id":"live-test", "rendered_prompt":system+"<|message_user|>"+prompt,
                    "finish_reason":"eos", "answer":"Friday", "engine_timings":{},
                    "prompt_rows":45, "decode_rows":17}
        with patch.object(moc_client,"dt",local_dt), patch.object(moc_client,"ask",side_effect=fake_ask):
            run=moc_client.ask_moc("What day was my meeting?", save=False)
        self.assertEqual(run["route"],"inkling")
        self.assertEqual(run["stages"][-1]["details"]["clock_policy"],"live_local_date_and_instant")

    def test_general_prompt_observes_facets_and_keeps_teacher_authority(self):
        def reply(prompt, **options):
            policy = options["messages"][0]["content"]
            self.assertNotIn("calendar", policy)
            self.assertIsNone(options["max_tokens"])
            self.assertTrue(options["fit_context"])
            return self.teacher(policy, answer="408")
        with patch.object(moc_client, "ask", side_effect=reply):
            run = moc_client.ask_moc("What is 17 times 24?", save=False)
        self.assertIn("scores", run["task_facets"])
        self.assertEqual((run["route"], run["admission"]["decision"]), ("inkling", "unrecognized"))
        self.assertEqual(run["stages"][-1]["details"]["clock_policy"], "general_text")

    def test_free_text_auto_and_explicit_caps_use_the_templated_live_slot(self):
        from io import BytesIO
        import path_native_client as transport
        question = "What is 17 times 24?"
        for ceiling, context_size, expected in ((None, 4096, 3788), (48, 4096, 48), (1200, 480, 172)):
            calls = []
            def post(opener, url, body):
                calls.append(url.rsplit("/", 1)[-1])
                if url.endswith("/apply-template"):
                    self.assertEqual(body["messages"][-1]["content"], question)
                    self.assertTrue(body["chat_template_kwargs"]["anpm_clock_supplied"])
                    return {"prompt":"tokenize the full conversation"}, 0
                if url.endswith("/tokenize"):
                    self.assertEqual(body["content"], "tokenize the full conversation")
                    return {"tokens":[1] * 300}, 0
                self.assertEqual(body["max_tokens"], expected)
                metadata = dict(request_id=body["anpm_request_id"], route="inkling", prompt_ids=[1]*300,
                                prompt_rows=300, decode_rows=1, before=0, after=0, lookup_us=0, record_us=0)
                return {"anpm":metadata, "choices":[{"message":{"content":"408"}}],
                        "__verbose":{"tokens":[2],"stop_type":"eos","prompt":body["messages"][0]["content"]}}, 1
            props = ('{"default_generation_settings":{"n_ctx":%d}}' % context_size).encode()
            opener = SimpleNamespace(open=lambda url, timeout: BytesIO(props))
            with self.subTest(ceiling=ceiling, context=context_size), patch.object(
                    transport, "build_opener", return_value=opener), patch.object(transport,"_post",side_effect=post):
                answer = moc_client.ask_moc(question, general_max_tokens=ceiling, save=False)
            self.assertEqual(calls, ["apply-template","tokenize","completions"])
            budget = answer["native"]["token_budget"]
            self.assertEqual((budget["requested"],budget["effective"],budget["reserve"]), (ceiling,expected,8))

    def test_auto_slot_recovery_runs_once_and_accounts_for_both_native_calls(self):
        from path_native_client import _continuation
        question = "What is 17 times 24?"
        calls = []
        def native(prompt, **options):
            prefix = _continuation.get()
            calls.append(prefix)
            self.assertEqual(options["messages"][-1]["content"], question)
            response = self.teacher(options["messages"][0]["content"], answer="" if not prefix else "408",
                                    finish="limit" if not prefix else "eos")
            response.update(id="empty" if not prefix else "complete", elapsed_ms=13, engine_timings={"predicted_n":10},
                            token_budget={"requested":None,"effective":10,"sampled":10})
            return response
        with patch.object(moc_client, "ask", side_effect=native):
            result = moc_client.ask_moc(question, save=False)
        self.assertEqual(calls, [None,(question,"\n")])
        self.assertEqual(result["answer"], "408")
        self.assertEqual((result["prompt_rows"],result["decode_rows"]), (84,20))
        self.assertEqual([c["request_id"] for c in result["foreground_teacher_calls"]], ["empty","complete"])
        attempts = result["native"]["visible_recovery"]["attempts"]
        self.assertEqual([(a["id"],a["answer"]) for a in attempts], [("empty",""),("complete","408")])
        self.assertEqual(result["native"]["elapsed_ms"],26)
        self.assertIn("native_budget_recovery",[s["name"] for s in result["stages"]])

    def test_explicit_caps_partial_text_and_structured_choices_do_not_retry(self):
        for cap, visible, choices in [(40,"",()),(None,"A partial answer",()),(None,"",("YES","NO"))]:
            def native(prompt, **options):
                result = self.teacher(options["messages"][0]["content"], answer=visible, finish="limit")
                result.update(token_budget={"requested":cap,"effective":40,"sampled":40})
                return result
            with self.subTest(cap=cap, visible=visible, choices=choices), patch.object(moc_client,"ask",side_effect=native) as call:
                answer = moc_client.native_control("Explain this",INSTANT,general_text=True,max_tokens=cap,answer_choices=choices)
            self.assertEqual(call.call_count,1)
            self.assertNotIn("visible_recovery", answer)

    def test_duplicate_identical_live_clock_rejected_only_in_system(self):
        for location in ("before", "after", "user"):
            def mock_render(prompt, **opts):
                policy = opts["messages"][0]["content"]
                prefix = policy.partition(". Current instant:")[0]
                rendered = {"before":prefix+"<|end_message|>"+policy,
                            "after":policy+"<|end_message|>"+prefix,
                            "user":policy+"<|message_user|>"+prefix}[location]
                return {"rendered_prompt":rendered}
            with self.subTest(location=location), patch.object(moc_client, "ask", side_effect=mock_render):
                if location=="user":
                    moc_client.native_control("calendar test", INSTANT, live_calendar=True)
                else:
                    with self.assertRaisesRegex(RuntimeError, "wall clock"):
                        moc_client.native_control("calendar test", INSTANT, live_calendar=True)

    def test_native_error_and_mixed_wall_clock_do_not_create_false_zero_rows(self):
        with patch.object(moc_client,"ask",side_effect=RuntimeError("native unavailable")):
            unavailable=moc_client.ask_moc("Describe the weather.", instant=INSTANT)
        def mixed(prompt, **opts):
            return {"rendered_prompt":"Current local calendar date in Asia/Tokyo: stale\n"+opts["messages"][0]["content"]}
        with patch.object(moc_client,"ask",side_effect=mixed):
            conflicting=moc_client.ask_moc("Describe the weather.", instant=INSTANT)
        for run in (unavailable,conflicting):
            self.assertEqual((run["route"],run["answer"],run["prompt_rows"],run["decode_rows"]),
                             ("error",None,None,None))
            self.assertEqual(run["stages"][-1]["status"],"error")
        self.assertIn("wall clock",conflicting["stages"][-1]["details"]["error"])
        self.assertEqual(moc_client.load_moc_runs(),[unavailable,conflicting])

    def test_invalid_clock_zone_and_prompt_never_call_model_or_save(self):
        with patch.object(moc_client,"ask") as inf:
            with self.assertRaises(ValueError):
                moc_client.ask_moc(QUERY,instant="2026-12-31T15:30")
            with self.assertRaises(ZoneInfoNotFoundError):
                moc_client.ask_moc(QUERY,instant=INSTANT,default_zone="unknown/place")
            with self.assertRaises(ValueError):
                moc_client.ask_moc(" ",instant=INSTANT)
        inf.assert_not_called()
        self.assertEqual(moc_client.load_moc_runs(),[])


if __name__ == "__main__":
    unittest.main()
