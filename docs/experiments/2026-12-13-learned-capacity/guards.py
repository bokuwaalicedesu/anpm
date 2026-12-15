"""Check teacher delegation after learning, without paying for the eight model calls again."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc

class TeacherReached(Exception):
    pass

def main():
    root=Path(__file__).parent
    run=Path(sys.argv[1])
    os.environ.update(ANPM_ROUTER_TEACHING='off',ANPM_AUTO_SLEEP='off')
    store=ram_admission_store(run/'store')
    questions=json.loads((root/'panel.json').read_bytes())['controls']
    results=[]
    for question in questions:
        with patch('moc_client.native_control',side_effect=TeacherReached):
            try:
                reply=ask_moc(question,admissions_path=store,grounded=True,save=False)
                results.append(dict(question=question,teacher_reached=False,route=reply['route']))
            except TeacherReached:
                results.append(dict(question=question,teacher_reached=True))
    (run/'delegation-after-learning.json').write_text(json.dumps(results,indent=2))
    assert all(x['teacher_reached'] for x in results)
    print(len(results),"requests reached the connected-teacher entry point")

if __name__=='__main__':main()
