"""Audit the public fallback boundary without a live model, renderer or personal state."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"research/scene-renderer")]
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_router_text import PROBING,NeedsTeacher
from moc_router_unanswered import completion_issue,enqueue_unanswered
from moc_router_cycle import FOLDER
from scene_contract import request_text
import generate


class CaptureBoundary(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.store=RamAdmissions(self.base/"store")
        self.serial=0
        mode=patch.dict(os.environ,{"ANPM_ROUTER_TEACHING":"manual","ANPM_SLEEP_GENERATIONS":"off"})
        mode.start()
        self.addCleanup(mode.stop)

    def receipt(self,prompt,answer="A completed answer.",**changes):
        self.serial+=1
        return dict(dict(id=f"native-{self.serial}",prompt=prompt,route="inkling",answer=answer,
                         prompt_rows=52,decode_rows=12,finish_reason="eos",engine_timings={}),**changes)

    def request(self,prompt,**kw):
        return ask_moc(prompt,admissions_path=self.store,grounded=True,save=False,**kw)

    def read(self,subdir):
        return [json.loads(p.read_text()) for p in sorted((self.store.path/FOLDER/subdir).glob("*.json"))]

    def test_unknown_domain_and_image_fallback_are_separate_and_keep_attachment_scope(self):
        prompts=["Write a haiku for an empty library.","Describe the pattern in the attached picture."]
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q)) as teacher:
            direct=self.request(prompts[0])
            image=self.request(prompts[1],image=str(self.base/"my-picture.png"))
        self.assertEqual(teacher.call_count,2)
        data=self.read("pending")
        self.assertEqual(len(data),2)
        for original,run,attached in zip(prompts,(direct,image),(False,True)):
            item=next(r for r in data if r["prompt"]==original)
            self.assertEqual((item["teacher_id"],item["image_present"],item["request_id"]),
                             (run["native"]["id"],attached,run["id"]))
            self.assertEqual(item["teacher_answer"],"A completed answer.")
            self.assertNotIn(str(self.base/"my-picture.png"),json.dumps(item))

    def test_count_qualification_probes_and_later_resident_hit_are_not_extra_requests(self):
        from moc_count_lesson import bind
        p="If I have 13 apples and I eat 4 apples, how many apples remain?"
        def teacher(q,*a,**kw):
            x,y=bind(q).inputs
            return self.receipt(q,f"{x-y} apples left.")
        with patch("moc_client.native_control",side_effect=teacher) as call:
            learned=self.request(p)
            warm=self.request(p.replace("13","15"))
        self.assertEqual(call.call_count,3)
        self.assertEqual(warm["route"],"moc")
        self.assertEqual(learned["admission"]["decision"],"admitted")
        self.assertEqual([r["teacher_id"] for r in self.read("pending")],[learned["native"]["id"]])
        self.assertFalse(warm.get("router_feedback"))
        # Same admitted subtract graph is inapplicable to a negative inventory.
        negative=p.replace("13","2")
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q,"There are too few apples.")):
            withheld=self.request(negative)
        self.assertEqual(withheld["route"],"inkling")
        self.assertTrue(any(r["prompt"]==negative for r in self.read("pending")))

    def test_mixed_parent_does_not_duplicate_the_missing_child(self):
        stamp=datetime(2026,12,31,15,30,tzinfo=timezone.utc)
        today="what day is today ?"
        tomorrow="what day will it be tomorrow ?"
        def teacher(q,*args,**kw):
            return self.receipt(q,"Saturday, 2027-01-02" if "tomorrow" in q else "Friday, 2027-01-01")
        with patch("moc_client.native_control",side_effect=teacher):
            self.request(today,instant=stamp)
            parent=self.request(today+" and "+tomorrow,instant=stamp)
        self.assertEqual(parent["route"],"hybrid")
        self.assertEqual(sorted(r["prompt"] for r in self.read("pending")),sorted([today,tomorrow]))
        self.assertFalse(parent.get("router_feedback"))
        self.assertEqual(len(parent["router_feedback_subtasks"]),1)

    def test_router_probes_bypass_and_anpm_only_never_generate_user_training_packets(self):
        # The local preview explicitly prohibits using a teacher for an unserved route.
        flag=PROBING.set(True)
        try:
            with patch("moc_client.native_control",side_effect=AssertionError("preview called native")):
                with self.assertRaises(NeedsTeacher):
                    self.request("Write a poem about a small sailboat.")
        finally:
            PROBING.reset(flag)
        p="Make a green cylinder."
        scene=self.request(request_text(p,128,128),scene_spec=(p,128,128,True))
        self.assertEqual(scene["route"],"deferred")
        js="export function createScene(THREE) { return {scene:new THREE.Scene(),camera:new THREE.PerspectiveCamera()}; }"
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q,js)):
            result=generate.run_scene(p,"inkling-only",self.base/"bypass",128,128,store=self.store.path,source_only=True)
        self.assertEqual(result["engine_route"],"inkling")
        self.assertFalse(self.read("pending") or self.read("unanswered"))

    def test_transport_failure_and_empty_or_truncated_receipts_stay_out_of_training(self):
        p="Write a haiku about a wooden chair."
        for teacher in (OSError("teacher transport unavailable"),
                        lambda q,*a,**kw:self.receipt(q,"unfinished",finish_reason="limit"),
                        lambda q,*a,**kw:self.receipt(q,"   ")):
            with patch("moc_client.native_control",side_effect=teacher):
                run=self.request(p)
            mark=run.get("router_feedback") or {}
            self.assertEqual(mark.get("decision"),"unanswered",run)
        data=self.read("unanswered")
        self.assertEqual(len(data),3)
        self.assertFalse(self.read("pending"))
        self.assertTrue(all(r["prompt"]==p and "teacher_answer" not in r for r in data))

    def test_failed_child_is_recorded_once_under_its_own_request(self):
        stamp=datetime(2026,12,31,15,30,tzinfo=timezone.utc)
        today="what day is today ?"
        tomorrow="what day will it be tomorrow ?"
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q,"Friday, 2027-01-01")):
            self.request(today,instant=stamp)
        with patch("moc_client.native_control",side_effect=OSError("teacher offline")):
            parent=self.request(today+" and "+tomorrow,instant=stamp)
        self.assertFalse(parent.get("router_feedback"))
        children=parent.get("router_feedback_subtasks",[])
        self.assertEqual([c["decision"] for c in children],["unanswered"])
        self.assertEqual([r["prompt"] for r in self.read("unanswered")],[tomorrow])
        self.assertEqual([r["prompt"] for r in self.read("pending")],[today])

    def test_scene_failure_before_a_teacher_receipt_and_after_completed_code_differ(self):
        prompt="Make a green cylinder."
        with patch("moc_client.native_control",side_effect=OSError("transport offline")):
            with self.assertRaises(ValueError):
                generate.run_scene(prompt,"anpm-enabled",self.base/"unavailable-scene",128,128,store=self.store.path)
        self.assertFalse(self.read("pending"))
        data=self.read("unanswered")
        self.assertEqual([(r["kind"],r["prompt"]) for r in data],[("scene",prompt)])
        source="export function createScene(THREE) { return {scene:123, camera:456}; }"
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q,source)), \
             patch("generate.render_file",side_effect=ValueError("Invalid renderer contract")):
            with self.assertRaises(ValueError):
                generate.run_scene(prompt,"anpm-enabled",self.base/"invalid-scene",128,128,store=self.store.path)
        self.assertEqual(len(self.read("unanswered")),1)
        ordinary=self.read("pending")
        self.assertEqual(len(ordinary),1)
        self.assertEqual((ordinary[0]["kind"],ordinary[0]["qualified"],ordinary[0]["teacher_program"]),
                         ("scene",False,None))

    def test_source_only_enabled_capture_and_collision_on_existing_output(self):
        p="Draw a gold box."
        out=self.base/"source-only"
        source="export function createScene(THREE){return {scene:1,camera:2};}"
        with patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q,source)) as teacher:
            first=generate.run_scene(p,"anpm-enabled",out,128,128,store=self.store.path,source_only=True)
            with self.assertRaises(FileExistsError):
                generate.run_scene("a different prompt","anpm-enabled",out,128,128,store=self.store.path)
        self.assertEqual(teacher.call_count,1)
        self.assertEqual(first["router_feedback"]["decision"],"queued")
        rows=self.read("pending")
        self.assertEqual([(r["prompt"],r["teacher_id"],r["qualified"]) for r in rows],
                         [(p,first["teacher_request_id"],False)])
        self.assertFalse(self.read("unanswered"))
        self.assertFalse((out/"scene.png").exists())
        self.assertEqual(json.loads((out/"inference.json").read_text())["router_feedback"],first["router_feedback"])

    def test_completed_teacher_followed_by_downstream_failure_is_context_only(self):
        import moc_client
        import moc_router_cycle
        resident=moc_client._ask_resident
        def fail_after_answer(*args,**kwargs):
            run=resident(*args,**kwargs)
            return dict(run,route="error",reason="Simulated downstream composition rejection")
        p="Write a haiku about a small red barn."
        with patch("moc_client._ask_resident",side_effect=fail_after_answer), \
             patch("moc_client.native_control",side_effect=lambda q,*a,**kw:self.receipt(q)):
            run=self.request(p)
        self.assertEqual(run["router_feedback"]["decision"],"queued")
        data=self.read("pending")
        self.assertEqual([(r["execution_status"],r["teacher_id"]) for r in data],[("error",run["native"]["id"])])
        self.assertFalse(self.read("unanswered"))
        nominations=[]
        def classify(question,labels):
            nominations.append(question)
            return labels[-1]
        result=moc_router_cycle._teach(dict(data[0],store=str(self.store.path)),classify)
        self.assertEqual(len(nominations),1)
        self.assertEqual((result["decision"],result["rules"]),("withheld",[]))

    def test_unanswered_helper_is_idempotent_concurrent_and_honors_disabled_policy(self):
        def mark(_):
            return enqueue_unanswered(self.store,prompt="What is visible?",request_id="teacherless-user-id",
                                      reason="Transport failure",kind="request",image_present=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            values=list(pool.map(mark,range(4)))
        self.assertCountEqual([v["decision"] for v in values],["unanswered","duplicate","duplicate","duplicate"])
        self.assertEqual(len(self.read("unanswered")),1)
        self.assertEqual(self.read("unanswered")[0]["image_present"],True)
        with patch.dict(os.environ,{"ANPM_ROUTER_TEACHING":"off"}):
            self.assertEqual(enqueue_unanswered(self.store,prompt="Other",request_id="other",
                             reason="offline")["decision"],"disabled")
        self.assertEqual(len(self.read("unanswered")),1)
        good=self.receipt("Prompt",decode_rows=0)
        self.assertIsNone(completion_issue(good))
        for changes in ({"id":None},{"route":"moc"},{"finish_reason":"limit"},{"answer":None},
                        {"prompt_rows":False},{"decode_rows":-1}):
            self.assertIsInstance(completion_issue(dict(good,**changes)),str)
