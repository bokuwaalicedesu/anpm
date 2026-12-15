"""Rebuild the three new router records from recorded teacher calls without transport."""
import json,os,socket,shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from moc_ram import RamAdmissions
from moc_context_links import contract_id
from moc_count_scope_teacher import reviewed_rows
from moc_count_math_language import key as formal_key,refresh
from moc_count_set_language import key as set_key,system_key,teach,teach_system
from inkling import save_report

assert socket.if_nameindex()==[(1,'lo')] and os.environ['PARENT_NET']!=os.readlink('/proc/self/ns/net')
origin=Path.home()/'.local/state/anpm/pathways'
live=RamAdmissions(origin)
keys=[formal_key(),set_key(),system_key()]
programs=[live.lookup_execution(k)['program'] for k in keys]
excluded={contract_id(k) for k in keys}
with TemporaryDirectory(prefix="count-meaning-rebuild-") as d:
    destination=Path(d)/"pathways";destination.mkdir()
    for p in origin.glob("*.apm"):
        if p.stem not in excluded:shutil.copy2(p,destination/p.name)
    shutil.copytree(origin/'count-scope-evidence',destination/'count-scope-evidence')
    store=RamAdmissions(destination)
    assert not any(store.lookup_execution(k) for k in keys)
    source=reviewed_rows(store)
    controls=[]
    for p in sorted((destination/'count-scope-evidence'/'calibration').glob('*.json')):controls.extend(json.loads(p.read_bytes()))
    result=[f(store,source,controls) for f in (refresh,teach,teach_system)]
    same=[store.lookup_execution(k)['program']==p for k,p in zip(keys,programs,strict=True)]
    assert all(same) and all(i['decision']=='admitted' for i in result)
    save_report(Path(__file__).with_name('rebuild-offline.json'),dict(same_program=same,qualification=result,rows=len(source),controls=len(controls),
                scope="Three reader records initially absent. Previously learned arithmetic graph and recorded teacher evidence retained."))
    print(same)
