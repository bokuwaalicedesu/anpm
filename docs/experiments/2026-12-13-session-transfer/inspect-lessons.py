"""Compare real native witnesses and recovered binary checkpoints to independent expected values."""
from hashlib import sha256
import json
import re
from pathlib import Path
import sys

from grade import read, write
from moc_admission import ram_admission_store
from moc_router_cycle import status

target=Path(sys.argv[1])
lessons=read(target/'session_A.json')
store=ram_admission_store(target/'store')
assert not lessons['prior_checkpoints'] and len(lessons['final_checkpoints'])==3
# Inputs and responses are taken from recorded native transactions. These expectations
# are independent of the graph executor and do not call its arithmetic dispatch.
expected={'A1':('OUT','subtract',24,(36,34),21), 'A4':('IN','add',38,(58,12),31),
          'A8':('OUT','subtract',24,(36,34),21)}
rows=[]
for row in lessons['rows']:
    if row['id'] not in expected: continue
    sign,op,new_result,two_result,item_result=expected[row['id']]
    learn=row['result']['learned_transfer']
    recovered=store.lookup(learn['context'])
    assert recovered['program']==['base','rate',op]
    nodes=recovered['graph']['nodes']
    assert [n['inputs'] for n in nodes] == [[],[],[0,1]] and recovered['graph']['output']==2
    expected_kinds=['original','semantic_direction','changed_amounts','two_holders','changed_item']
    observations=recovered['provenance']['observations']
    assert [v['kind'] for v in observations]==expected_kinds
    calls=row['native_calls']
    assert [v['request_id'] for v in observations]==[v['id'] for v in calls]
    assert observations==learn['observations']
    assert all(v['answer_sha256']==sha256(c['answer'].encode()).hexdigest() for v,c in zip(observations,calls))
    assert all(v['provider']=='Inkling 2 Mini' and v['model'] and v['adapter'] for v in observations)
    assert len({v['request_id'] for v in observations})==len(calls)
    assert calls[1]['answer'].strip()==sign and int(calls[2]['answer'])==new_result
    assert tuple(map(int,re.fullmatch(r'(\d+)\s*,\s*(\d+)',calls[3]['answer'].strip()).groups()))==two_result
    assert int(calls[4]['answer'])==item_result
    assert '31 apples' in calls[2]['messages'][-1]['content'] and '7 apples' in calls[2]['messages'][-1]['content']
    assert all(f'{n} apples' in calls[3]['messages'][-1]['content'] for n in (47,23,11))
    assert '26 pencils' in calls[4]['messages'][-1]['content'] and '5 pencils' in calls[4]['messages'][-1]['content']
    rows.append(dict(id=row['id'],prompt=row['prompt'],primary=calls[0]['answer'],direction=sign,
                     changed_amounts=new_result,two_holders=two_result,changed_item=item_result,
                     graph=recovered['graph'],contract=learn['context'],teacher=calls[0]['native_request_id'],
                     request_ids=[v['request_id'] for v in observations]))
assert len(rows)==3
primary_sums={k:sum(c[k] for r in lessons['rows'] if r['kind']=='teach' for c in r['native_calls'])
              for k in ('prompt_rows','decode_rows')}
checkpoint_files=[dict(file=f.name,bytes=f.stat().st_size,sha256=sha256(f.read_bytes()).hexdigest()) for f in sorted((target/'store').glob('*.apm'))]
all_paths=[files for files in sorted(target.glob('session_?.json'))]
for file in all_paths:
    session=read(file)
    if session['session']!='session_A':
        assert session['prior_checkpoints']==lessons['final_checkpoints']
    assert session['final_checkpoints']==lessons['final_checkpoints']
write(target/'lessons.json',dict(lessons=rows,teacher_positions=primary_sums,checkpoints=checkpoint_files,
                                recovered_memory=store.measure(),router_worker=status(store)))
print(len(rows),'verified signs and packed programs,',len(checkpoint_files),'durable pathways')
