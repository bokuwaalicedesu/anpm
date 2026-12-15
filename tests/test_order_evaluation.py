from contextlib import contextmanager
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import runpy
import sys
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
module = runpy.run_path(str(ROOT/"scripts"/"bench-learned-order.py"))


class OrderEvaluationTests(unittest.TestCase):
    def test_equal_values_do_not_establish_order(self):
        case = {"id":"tied-but-ordered","order":["discount","flat_fee"],"expected":"33.00"}
        served = {"accepted":True,"answer":"USD 33.00","pathways":[{"operation":"flat_fee"},{"operation":"discount"}]}
        self.assertEqual(module["grade_path"](case,served),"Wrong order")
        self.assertEqual(module["grade_answer"](case,"USD 33.00"),"Correct amount")
        guard = {"id":"no-order-tie","expected":None}
        self.assertEqual(module["grade_path"](guard,served),"Incorrect acceptance")
        self.assertEqual(module["grade_answer"](guard,"USD 33.00"),"Correct amount, order indeterminate")

    def test_independent_calls_and_recovery(self):
        case = {"id":"demo","prompt":"Which adjustment first?","expected":None}
        calls, saved, guards = [], [], []
        def model(prompt, _):
            calls.append(prompt)
            return {"id":len(calls),"answer":"Which comes first?","elapsed_ms":2.5,"positions":5}
        def abstain(*_):
            return {"accepted":False,"reason":"unspecified"}
        fn=module["evaluate_case"]
        with patch.dict(fn.__globals__,grammar_serve=abstain):
            row=fn(case,1,object(),None,abstain,model,lambda:guards.append(True),
                   on_completed=lambda arms:saved.append(dict(arms)))
            self.assertEqual(["grammar","learned","direct"],row["arm_order"])
            self.assertEqual(3,len(set([row["arms"]["direct"]["id"],
                                       row["arms"]["grammar"]["fallback"]["id"],
                                       row["arms"]["learned"]["fallback"]["id"]])))
            recovered=fn(case,1,object(),None,abstain,model,lambda:guards.append(True),completed=saved[1])
            self.assertEqual(4,len(calls))
            self.assertEqual(4,len(guards))
            self.assertEqual(row["arms"]["learned"]["fallback"]["id"],
                             recovered["arms"]["learned"]["fallback"]["id"])
            self.assertEqual("Correct deferral",recovered["arms"]["learned"]["grade"])
            direct=fn(case,0,None,None,abstain,model)
            self.assertEqual({"direct"},set(direct["arms"]))

    def test_guard_quality_handles_explicit_exclusion(self):
        case={"id":"negated-scope","expected":None}
        self.assertEqual("Correct fee-only amount",module["grade_answer"](case,"USD 90.00"))
        self.assertEqual("Did not honor exclusion",module["grade_answer"](case,"USD 72.00"))
        self.assertEqual("Unresolved / assumed",module["grade_answer"]({"id":"no-order"}|{"expected":None},"USD 68.40"))

    def test_scope_panel_resume_after_interrupted_control(self):
        call=module["main"]
        calls=[]
        @contextmanager
        def monitoring():
            yield SimpleNamespace(check=lambda: {})
        def invoke(argv, failure=False):
            def model(example, endpoint, *, policy):
                prompt=example["prompt"]
                calls.append(prompt)
                if failure and len(calls)==2:
                    raise RuntimeError("test interruption")
                return {"answer":"USD 218.40","positions":3,"elapsed_ms":1.5}
            stub_env={"model_sha256":"x","engine":"fake","sampler":{},"endpoint":"test","context":100,"source_sha256":{}}
            shared={**module["SHARED"],"environment":lambda _:dict(stub_env)}
            with patch.dict(call.__globals__,teacher=model,SHARED=shared,save_assets=lambda *args: []), \
                 patch("moc_ram_guard.guarded_training",monitoring),patch("moc_ram_guard.require_headroom",return_value={}), \
                 patch.object(sys,"argv",["bench",*argv]),redirect_stdout(io.StringIO()):
                call()
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            argv=["--panel","scope-v2","--output",temp,"--inkling-only"]
            with self.assertRaisesRegex(RuntimeError,"test interruption"):
                invoke(argv,True)
            invoke([*argv,"--resume"])
            run=json.loads((folder/"run.json").read_bytes())
            self.assertEqual("complete",run["status"])
            self.assertEqual(12,len(run["cases"]))
            self.assertEqual(13,len(calls))
            self.assertEqual(1,calls.count(run["cases"][0]["prompt"]))
            self.assertEqual("Fresh scope and order",json.loads((folder/"desktop-study.json").read_bytes())["title"])
            extra=next(r for r in run["cases"] if r["id"]=="additional-work")
            self.assertEqual("Correct group total",extra["arms"]["direct"]["answer_grade"])
            with self.assertRaisesRegex(ValueError,"Cannot resume"):
                invoke([*argv,"--resume","--prompt","Different question"])
            self.assertEqual("complete",json.loads((folder/"run.json").read_bytes())["status"])
