"""Check the architecture snapshot independently of the mutable checkout; optionally replay two local trials."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]

def verify(replay):
    freeze=json.loads((HERE/'architecture-freeze.json').read_text())
    archive=HERE/freeze['archive_file']
    def digest(path):
        return sha256(path.read_bytes()).hexdigest()
    if digest(archive)!=freeze['archive_sha256']:
        raise ValueError('Archive digest mismatch')
    with tarfile.open(archive) as tar:
        if len(tar.getmembers())!=len(freeze['artifacts']):
            raise ValueError('Archive member count mismatch')
        for member in tar.getmembers():
            if not member.isfile() or sha256(tar.extractfile(member).read()).hexdigest()!=freeze['artifacts'][member.name]:
                raise ValueError(f'Damaged freeze member {member.name}')
        if not replay:
            return
        with tempfile.TemporaryDirectory(prefix='anpm-freeze-replay-') as tmp:
            root=Path(tmp)
            tar.extractall(root,filter='data')
            study=root/HERE.relative_to(ROOT)
            observed=json.loads((study/'evaluation.json').read_text())
            for name,arm in (('Exceeds at equality','after'),('Canonical guard regression','before')):
                index=next(i for i,r in enumerate(observed['cases']) if r['name']==name)
                out=root/f'{arm}.json'
                subprocess.run([sys.executable,str(study/'evaluate-public.py'),'--index',str(index),'--arm',arm,
                                '--model',str(study/'model.json'),'--output',str(out)],cwd=root,check=True)
                result=json.loads(out.read_text())
                original=observed['cases'][index][arm]
                if any(result[k]!=original[k] for k in ('answer','route','grade','prompt_rows','decode_rows')):
                    raise ValueError(f'Replay differs for {name}')
    print('Archived runtime restored both local routes and answers in fresh processes.')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--replay',action='store_true')
    verify(ap.parse_args().replay)
    print('Archive SHA-256 and member hashes match.')
