"""Apply the original task scoring to separately declared expected placements."""
import importlib.util,sys
from pathlib import Path

D=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("independent_grader",D.parent/"grade.py")
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.D=D
mod.PAIRS.update(U01=("Will","Sadie"),U02=("Toby","Lana"),U03=("Kian","Jean"),
                 U04=("Elin","Alec"),U05=("Faye","Ivo"),U06=("Dora","Hugh"))
mod.main(sys.argv[1])
