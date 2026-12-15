"""Record that the real WSLg application opened the published study."""
from datetime import datetime,timezone
from hashlib import sha256
import json
import subprocess
from pathlib import Path
from time import sleep

HERE=Path(__file__).resolve().parent
UNIT="anpm-quantity-evidence-20261213.service"
TITLE="ANPM · Learning numerical relationships"

def main():
    ps=subprocess.check_output(["systemctl","--user","show","-p","MainPID","--value",UNIT],text=True).strip()
    argv=Path("/proc",ps,"cmdline").read_bytes().decode().split(chr(0))
    if "quantity-automatic" not in argv: raise RuntimeError("Intended study process is missing")
    for _ in range(40):
        lines=subprocess.check_output(["xwininfo","-root","-tree"],text=True).splitlines()
        window=next((line.strip() for line in lines if TITLE in line),None)
        if window: break
        sleep(.25)
    if not window:raise RuntimeError("The named native window did not open")
    root=HERE.parents[3]
    runtime={str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in [root/"scripts"/n for n in
             ("path_desktop.py","moc_client.py","moc_part_quantity.py","moc_part_quantity_teaching.py")]}
    out=dict(utc=datetime.now(timezone.utc).isoformat(),unit=UNIT,pid=int(ps),argv=argv,window=window,
             workspace=str(root),study="quantity-automatic",runtime=runtime)
    (HERE/"native/live-window.json").write_text(json.dumps(out,indent=2)+"\n")
    print(window)
if __name__=="__main__":main()
