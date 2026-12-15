"""Pre-change public entry. Stop immediately on native call to prevent accidental teaching."""
from pathlib import Path
from hashlib import sha256
import json
from unittest.mock import patch
from moc_client import ask_moc
from moc_admission import ram_admission_store
from moc_router_text import NeedsTeacher
here=Path(__file__).resolve().parent
old=here/'before.sha256'
for row in old.read_text().splitlines():
    digest, filename=row.split(None,1)
    if sha256(Path(filename).read_bytes()).hexdigest()!=digest:
        raise SystemExit('Baseline sources changed; retain saved result')
store=ram_admission_store(here/'store-before'); results=[]
for file in ('panel.json','multiple-items.json'):
    for key,rows in json.loads((here/file).read_text()).items():
        if not key.startswith("session_"): continue
        for case,kind,prompt,*target in rows:
            called=[]
            def intercept(question,*args,**kw):
                called.append(question)
                raise NeedsTeacher()
            with patch('moc_client.native_control',side_effect=intercept):
                try: out=ask_moc(prompt,grounded=True,admissions_path=store,save=False)
                except NeedsTeacher: out={'route':'teacher boundary','answer':None}
            results.append(dict(id=case,session=key,kind=kind,prompt=prompt,route=out.get('route'),
                                answer=out.get('answer'),called=called,targets=target))
(here/'before-boundaries.json').write_text(json.dumps(results,indent=2)+'\n')
print(len(results), 'rows', sum(bool(r['called']) for r in results),'with attempted teacher')
