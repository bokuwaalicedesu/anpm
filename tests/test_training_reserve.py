from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from moc_curriculum import CurriculumTrainer
from moc_ram import RamAdmissions
from moc_ram_guard import LowMemoryError, cgroup_limits, require_headroom
from moc_training_supervisor import supervise

FIXTURE = {"linux":{"available_bytes":11,"total_bytes":100,"available_percent":11.0}}
EXAMPLE = {"id":"example","prompt":"fixture"}
CHILD = """
from pathlib import Path
import sys, time
sys.path.insert(0,sys.argv[1])
from moc_curriculum import CurriculumTrainer
from moc_ram import RamAdmissions
root=Path(sys.argv[2])
def compile_job(*args):
    (root/'ready').touch()
    time.sleep(20)
    return {'status':'rejected'}
with CurriculumTrainer(root/'journal',RamAdmissions(root/'store'),lambda example:{'answer':'durable'},compile_job) as trainer:
    r=trainer.teach({'id':'example','prompt':'fixture'})
    trainer.wait(r['job_id'])
"""


class TrainingReserveTest(unittest.TestCase):
    def test_exact_threshold_and_rounding(self):
        for available,blocked in ((100000,True),(99999,True),(100001,False)):
            info = {"windows_host":{"available_bytes":available,"total_bytes":1000000,
                                    "available_percent":round(available/10000,3)},**FIXTURE}
            with patch("moc_ram_guard.memory_snapshot",return_value=info):
                if blocked:
                    with self.assertRaisesRegex(LowMemoryError,"windows_host"):
                        require_headroom()
                else:
                    self.assertEqual(require_headroom(),info)

    def test_finite_parent_limit_and_unlimited_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            mount=root/"cgroups"
            (root/"proc/self").mkdir(parents=True)
            (root/"proc/self/cgroup").write_text("0::/user.slice/session.scope\n")
            child=mount/"user.slice/session.scope"
            child.mkdir(parents=True)
            (mount/"memory.max").write_text("max")
            (child/"memory.max").write_text("max")
            (child.parent/"memory.max").write_text("128")
            (child.parent/"memory.current").write_text("120")
            self.assertEqual(cgroup_limits(root/"proc",mount),{"cgroup:user.slice":(8,128)})

    def test_unreadable_host_counter_stops(self):
        with patch("moc_ram_guard.host_memory",side_effect=OSError("counter unavailable")),patch("moc_ram_guard._WSL",True):
            with self.assertRaisesRegex(LowMemoryError,"counter unavailable"):
                require_headroom()

    def test_preflight_never_launches_on_low_memory(self):
        with patch("moc_training_supervisor.subprocess.Popen") as spawn:
            def low():
                raise LowMemoryError("fixture threshold")
            self.assertEqual(supervise(["unused"],sample=low),75)
            spawn.assert_not_called()

    def test_crossing_stops_live_worker_then_recovers_teacher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def sample():
                if (root/"ready").exists():
                    raise LowMemoryError("fixture 10% host RAM")
                return FIXTURE
            result=supervise([sys.executable,"-c",CHILD,str(SCRIPTS),tmp],root/"stop.json",interval=.025,sample=sample)
            self.assertEqual(result,75)
            self.assertEqual(json.loads((root/"stop.json").read_bytes())["status"],"stopped_for_ram")
            with CurriculumTrainer(root/"journal",RamAdmissions(root/"store"),lambda _:self.fail("duplicate teacher"),
                                   lambda e,a,*_:{"status":"rejected","answer":a["answer"]}) as trainer:
                rec=trainer.teach(EXAMPLE)
                self.assertTrue(rec["reused_job"])
                job=trainer.wait(rec["job_id"],timeout=2)
                self.assertEqual(job["attempts"],2)
                self.assertEqual(job["result"]["answer"],"durable")

    def test_shards_follow_source_order_and_detect_changes(self):
        inventory=runpy.run_path(str(SCRIPTS/"prepare-inkling-source.py"))["inventory"]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shards=[]
            for name,content in (("z",b"first"),("a",b"second")):
                (root/name).write_bytes(content)
                shards.append({"file":name,"bytes":len(content),"sha256":sha256(content).hexdigest()})
            manifest=root/"manifest.json"
            manifest.write_text(json.dumps({"schema":"anpm.ordered-source.v1","model":"thinkingmachines/Inkling-2-Mini",
                    "stage":"unit test only","source_reference":"synthetic fixture","encoding":"raw bytes",
                    "selection_and_order":"given ordinal","shards":shards}))
            ref=sha256(manifest.read_bytes()).hexdigest()
            result=inventory(manifest,ref,check=lambda:FIXTURE)
            self.assertEqual([x["file"] for x in result["shards"]],["z","a"])
            self.assertEqual(result["bytes"],11)
            with self.assertRaisesRegex(ValueError,"manifest differs"):
                inventory(manifest,"0"*64,check=lambda:FIXTURE)
            (root/"z").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"Shard 0 differs"):
                inventory(manifest,ref,check=lambda:FIXTURE)
