"""Source-only induction in a private shadow after the streaming evaluations."""
from pathlib import Path
import os,json,shutil,sys
from hashlib import sha256
from moc_ram import RamAdmissions
import moc_interval_induction as m
from inkling import save_report
D=Path(__file__).resolve().parent
root=Path.home()/'.cache/anpm/study/2026-12-14-phase3-resumed'
target=root/('interval-v2' if 'v2' in sys.argv else 'interval')
source=json.loads((D.parent/'138-144/batch/row-138.json').read_bytes())
item=source['review']
assert item['teacher_id']==source['native_request']
def main():
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    if not target.exists():shutil.copytree(root/'161-169/after',target)
    store=RamAdmissions(target)
    folder=m.teacher_directory(item,store)
    folder.mkdir(exist_ok=True,parents=True)
    if 'v2' in sys.argv:
        for saved in sorted((D/'evidence').glob('*.json')):
            if saved.name!='proof.json':shutil.copyfile(saved,folder/saved.name)
    q=item['prompt']
    code,perm,result=m.literal(item['teacher_answer'],q)
    if 'source' in sys.argv:
        proof=m.verify(folder,'source',q,code,perm,True)
        save_report(D/'source-proof.json',proof)
    else:
        decision=m.qualify(item,store,item['proposed_domain'])
        print(decision)
        save_report(D/'candidate.json',dict(candidate=str(target),proof=decision,path=str(folder),
                    module_sha256=sha256(Path(m.__file__).read_bytes()).hexdigest()))
    shutil.copytree(folder,D/'evidence',dirs_exist_ok=True)
if __name__=='__main__':main()
