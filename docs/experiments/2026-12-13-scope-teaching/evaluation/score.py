"""Run the independently frozen panel through the Phase 3 production desktop protocol."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
original = HERE.parents[1] / "2026-12-13-phase3-first32/evaluation/score.py"
spec = spec_from_file_location("phase3_offline",original)
evaluator = module_from_spec(spec)
spec.loader.exec_module(evaluator)
evaluator.HERE = HERE

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm")
    parser.add_argument("store",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--worker",action="store_true")
    parser.add_argument("--confirmation", action="store_true", help="Use the additional sealed confirmation panel")
    args = parser.parse_args()
    if args.confirmation:
        evaluator.HERE = HERE / "confirmation"
    args.originals = False
    if args.output.exists(): raise FileExistsError(args.output)
    if args.worker:
        evaluator.worker(args)
    else:
        env = dict(os.environ, ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off", ANPM_TOPIC_TEACHING="off",
                   ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"), ANPM_TEACHER_ADAPTER="disconnected")
        subprocess.run(["unshare","-Urn","--",sys.executable,"-B",__file__,*sys.argv[1:],"--worker"],check=True,env=env)
