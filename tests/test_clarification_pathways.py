"""A teacher can qualify a clarification only for the observed missing input."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import moc_clarification as cl
from moc_client import ask_moc
from moc_dendrite_handoff import enqueue
from moc_graph_codec import pack_graph
from moc_grounded_vision import Line
from moc_ram import RamAdmissions

AMOUNT = "A rate changed by 10 percent. How much?"
OVEN = "What is the oven setting in Fahrenheit?"


def native(answer, **overrides):
    return dict({"route":"inkling", "finish_reason":"eos", "answer":answer, "id":"test-observation",
                 "prompt_rows":42, "decode_rows":7, "engine_timings":{}}, **overrides)


def lines(*readings, appliance="CONVECTION OVEN"):
    return [Line(appliance,15,125,0,15), Line("SET TEMPERATURE",20,160,20,30),
            *(Line(text,50,100,40+i*15,50+i*15) for i,text in enumerate(readings))]


class ClarificationPathways(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store=RamAdmissions(self.directory.name)

    def ask(self, prompt, image=None):
        return ask_moc(prompt, admissions_path=self.store, grounded=True, image=image, save=False)

    def test_percentage_teacher_then_changed_request_after_restart(self):
        with patch("moc_client.native_control", return_value=native(cl.ACTIONS["percentage_missing_base"][2])) as teacher:
            cold=self.ask(AMOUNT)
            self.assertTrue(teacher.call_args.kwargs["clarification_choice"])
            self.assertEqual((cold["route"],cold["negative_lesson"]["decision"]),("inkling","admitted"))
            self.store=RamAdmissions(self.directory.name)
            hot=self.ask("The value has changed by 7%. How much is that?")
            self.assertEqual(teacher.call_count,1)
        self.assertIn("7%",hot["answer"])
        self.assertEqual((hot["route_kind"],hot["negative_lesson"]["decision"],hot["decode_rows"]),
                         ("anpm_clarification","hit",0))
        row=self.store.lookup(hot["negative_lesson"]["contract"])
        self.assertEqual(row["program"],["missing_percentage_inputs","ask_change_inputs"])
        codes, edges = pack_graph(row["graph"],row["program"])
        self.assertEqual((len(codes),edges),(4,b"\0"))
        self.assertNotIn(cold["answer"],str(row))
        # The positive lesson schedules real discovery. Drain that worker before
        # TemporaryDirectory removes the checkpoint its job is still reading.
        def enqueue_in_fixture(store, context):
            worker = enqueue(store, context)
            if worker is not None:
                self.addCleanup(worker.result)
            return worker

        with (patch("moc_dendrite_handoff.enqueue", side_effect=enqueue_in_fixture),
              patch("moc_client.native_control",return_value=native("220 litres\n200 + 200 * 0.10 = 220 litres")) as teacher):
            good=self.ask("A tank held 200 litres and increased by 10 percent. What is the new volume?")
            self.assertNotIn("negative_lesson",good)
            self.assertEqual(good["admission"]["decision"],"admitted")
            self.assertFalse(teacher.call_args.kwargs.get("clarification_choice"))

    def test_missing_image_compiles_ordinary_teacher_meaning_and_rejects_neighbours(self):
        for text in ("The oven setting in Fahrenheit cannot be determined because the required attached PNG is missing.",
                     "Missing information: no oven display/PNG was attached, so the temperature in °F cannot be read.",
                     "No photo was supplied. Please attach the oven image."):
            self.assertTrue(cl.absent_image_reply(text),text)
        for text in ("If no photo was supplied, please upload a photo.", "No image was attached, but it reads 220.",
                     "Please attach a clearer image.", "The image is attached.", "Please attach a photo of a display. It is off.",
                     "I can't read the attached photo.", "No image was attached. It might be 375 F.", "No photo was not attached."):
            self.assertFalse(cl.absent_image_reply(text),text)
        with patch("moc_client.native_control",return_value=native("No photo was supplied.")) as teacher:
            result=self.ask(OVEN)
            self.assertEqual(result["negative_lesson"]["decision"],"admitted")
            self.assertNotIn("clarification_choice",teacher.call_args.kwargs)

    def test_disagreeing_teacher_incomplete_call_and_extra_claim_never_publish(self):
        intended=cl.ACTIONS["oven_missing_image"][2]
        for wrong in (native(cl.ACTIONS["oven_unreadable_setting"][2]),
                      native(intended+" It was 350 degrees."),
                      native(intended,finish_reason="limit"),native(intended,prompt_rows=0),
                      native(intended,route="moc")):
            with self.subTest(wrong=wrong),patch("moc_client.native_control",return_value=wrong):
                result=self.ask(OVEN)
                self.assertEqual(result["negative_lesson"]["decision"],"rejected")
                self.assertEqual(self.store.records(),[])

    def test_image_absence_and_unreadable_are_independent_and_fresh(self):
        with patch("moc_client.native_control", return_value=native(cl.ACTIONS["oven_missing_image"][2])) as teacher:
            first=self.ask(OVEN)
            second=self.ask("How hot is the oven in Celsius?")
            self.assertIn("Celsius",second["answer"])
            self.assertEqual(first["negative_lesson"]["decision"],"admitted")
            self.assertEqual(teacher.call_count,1)
        with patch("moc_grounded_desktop.read_ocr",side_effect=[lines("ome"),lines("??"),lines("145 C")]) as read:
            with patch("moc_client.native_control",return_value=native(cl.ACTIONS["oven_unreadable_setting"][2])) as teacher:
                cold=self.ask(OVEN,"oven-a.png")
                self.assertEqual(cold["negative_lesson"]["reason"],"oven_unreadable_setting")
                self.assertEqual(cold["negative_lesson"]["decision"],"admitted")
                warm=self.ask("How hot is the oven in Celsius?","oven-b.png")
                self.assertEqual(warm["execution_route"],"ANPM clarification + OCR")
                self.assertIn("Celsius",warm["answer"])
                self.assertEqual(teacher.call_count,1)
            with patch("moc_client.native_control",return_value=native("293 degrees Fahrenheit.")) as teacher:
                fixed=self.ask(OVEN,"oven-fixed.png")
                self.assertNotIn("negative_lesson",fixed)
                self.assertEqual(fixed["route"],"inkling")  # no positive oven program in this fixture
                teacher.assert_called_once()
            self.assertEqual(read.call_count,3)

    def test_archived_unreadable_box_and_contrasting_modes(self):
        m2 = [Line("CONVECTION OVEN",44,353,39,62), Line("SET TEMPERATURE",226,524,124,147),
              Line("ss SS",307,398,195,223)]
        self.assertEqual(cl.oven_observation("F","m2.png",m2).reason,"oven_unreadable_setting")
        for text in ("s x","ss OFF","OFF","hot","one hundred","145 C"):
            with self.subTest(text=text):
                self.assertIsNone(cl.oven_observation("F","m2.png",m2[:2]+[Line(text,307,398,195,223)]))

    def test_other_causes_and_borderline_inputs_stay_with_teacher(self):
        for prompt in (AMOUNT+" Assume 100.", "A rate changed by 0 percent. How much?",
                       "The rate changed by 10%. How much is 10% of 80?",
                       "A rate changed by 120%. How much?", ""):
            self.assertIsNone(cl.percentage_observation(prompt))
        for observed in (None, [], lines("12"),lines("350 K"),lines("150 C","160 C"),lines("OFF"),
                         lines("one hundred degrees Celsius"),lines("??",appliance="WATER HEATER")):
            self.assertIsNone(cl.oven_observation("F","oven.png",observed))
        with patch("moc_grounded_desktop.read_ocr",side_effect=OSError("OCR unavailable")), \
                patch("moc_client.native_control",return_value=native(cl.ACTIONS["oven_unreadable_setting"][2])):
            self.assertNotIn("negative_lesson",self.ask(OVEN,"oven.png"))
        self.assertEqual(self.store.records(),[])


if __name__=="__main__":
    unittest.main()
