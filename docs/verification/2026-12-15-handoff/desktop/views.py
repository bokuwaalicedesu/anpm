"""Open the real WSLg screens and redirect the existing verification program's captures to this audit."""
import importlib.util
import os
from pathlib import Path
import shutil
import socket
import tempfile

out = Path(__file__).resolve().parent
study = Path("docs/experiments/2026-12-14-race-wording").resolve()
source = Path.home() / ".local/state/anpm/pathways"
assert socket.if_nameindex() == [(1, "lo")]
with tempfile.TemporaryDirectory() as temp:
    copy = shutil.copytree(source, Path(temp, "pathways"))
    os.environ.update(ANPM_CHECKPOINT_DIR=str(copy), ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off", XDG_STATE_HOME=temp)
    spec = importlib.util.spec_from_file_location("study_verifier", study / "desktop/verify.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    verifier.HERE = out
    verifier.TEACHER_BLOCKED.set(True)
    verifier.verify(verifier.RamAdmissions(copy))
