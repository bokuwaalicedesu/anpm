"""Exercise the real native input widget and Run prompt button on the personal store."""
from pathlib import Path
import json
from time import monotonic, sleep
import tkinter as tk
from path_desktop import Desktop

here=Path(__file__).resolve().parent
cases=json.loads((here/"personal-recovery.json").read_text())["repeats"]
tkroot=tk.Tk()
tkroot.withdraw()
app=Desktop(tkroot)
ui=app.composition
rows=[]
try:
    for source in cases:
        ui.set_prompt(source["prompt"])
        ui.ask.invoke()
        end=monotonic()+20
        while ui.busy and monotonic()<end:
            tkroot.update()
            sleep(.02)
        assert not ui.busy
        run=ui.records[-1]
        assert run["prompt"]==source["prompt"] and run["answer"]==source["answer"]
        assert run["route"]=="moc" and run["prompt_rows"]==run["decode_rows"]==0
        rows.append({k:run[k] for k in ("id","prompt","answer","route","elapsed_ms","prompt_rows","decode_rows","bindings","admission")})
    (here/"desktop.json").write_text(json.dumps(rows,indent=2)+"\n")
    print([(r["answer"],r["elapsed_ms"]) for r in rows])
finally:
    app.close()
