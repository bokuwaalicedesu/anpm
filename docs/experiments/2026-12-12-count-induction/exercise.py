"""Measure public desktop entry point, reopening a private checkpoint for every request."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'scripts'))
from moc_client import ask_moc
from moc_ram import RamAdmissions

story = "If I have 200 apples and I eat 3 how many do I have left ?"
requests = (story, story, "I started with 54 apples, then I eat 8. How many apples are left?",
            "If I have 20 apples and I buy 4 how many do I have left ?",
            "I have 33 apples and I buy 9, how many do I have left?",
            "200 apples minus 3 apples", "200 - 3", "31 pears minus 8 pears", "6 - 13")
rows = []
with TemporaryDirectory(prefix="count-study-") as tmp:
    for prompt in requests:
        before = len(list(Path(tmp).glob('*.apm')))
        r = ask_moc(prompt, admissions_path=RamAdmissions(tmp), grounded=True, save=False)
        keys = ('id','created_at','answer','prompt','route','admission','elapsed_ms','ordinary_wall_ms',
                'prompt_rows','decode_rows','qualification','stages','reason')
        row = {k:r.get(k) for k in keys}
        row.update(graphs_before=before, graphs_after=len(list(Path(tmp).glob('*.apm'))))
        rows.append(row)
        (HERE/'results.json').write_text(json.dumps(rows,indent=2)+'\n')
        print(prompt, '->', row['answer'], row['route'], row['admission']['decision'],row['graphs_after'],flush=True)
