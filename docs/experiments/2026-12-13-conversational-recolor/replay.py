"""Requalify real teacher observations against the target store and exercise conversational edits."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'research/scene-renderer'),str(ROOT/'scripts')]
from generate import module_text, qualify, run_scene
from moc_admission import ram_admission_store
from scene_edit_learning import ask_models

HERE=Path(__file__).resolve().parent


def native_events(request_id):
    journal=Path.home()/'.local/state/anpm/native-events.jsonl'
    with journal.open('rb') as stream:
        events=[json.loads(line) for line in stream if request_id.encode() in line]
    finish=[e for e in events if e.get('kind')=='finish']
    if len(finish)!=1 or finish[0].get('route')!='inkling' or finish[0].get('reason')!='eos':
        raise ValueError('Expected an authenticated Inkling execution')
    return events


def verify_source(folder,receipt):
    rows=native_events(receipt['teacher_request_id'])
    pieces=[r['piece'] for r in rows if r.get('kind')=='token']
    assert pieces[-2:]==['<|end_message|>','<|content_model_end_sampling|>']
    tokens=''.join(pieces[:-2])
    completion=(folder/'completion.txt').read_text()
    module=(folder/'scene.mjs').read_text()
    if (tokens.strip()!=completion.strip() or module_text((folder/'answer.txt').read_text())[0]!=module
            or sha256(module.encode()).hexdigest()!=receipt['module_sha256']):
        raise ValueError('Historical source failed teacher evidence validation')


def replay_observations(color):
    prior=json.loads((HERE/'lessons'/color/'learning.json').read_text())
    observations=prior['scene_connection']['teacher_calls']
    for obs in observations:
        rows=native_events(obs['id'])
        tokens=[r['piece'] for r in rows if r.get('kind')=='token']
        assert tokens and tokens[-1] in ('<|content_model_end_sampling|>','<|endoftext|>')
        pieces=''.join(tokens[:-1]).removesuffix('<|end_message|>')
        if pieces.strip()!=obs['answer'].strip():
            raise ValueError("Archived binding answer differs from the native receipt")
    return observations


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--out',type=Path,required=True)
    cli.add_argument('--store',type=Path, required=True)
    cli.add_argument('--reuse-receipts',action='store_true')
    args=cli.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    store=ram_admission_store(args.store)
    summary=[]
    for color in ['red','green']:
        target=args.out/('teacher-'+color)
        shutil.copytree(HERE/'lessons'/color,target)
        receipt=json.loads((target/'inference.json').read_text())
        verify_source(target,receipt)
        observer=ask_models
        if args.reuse_receipts:
            observer=lambda p,s,g:replay_observations(color)
        lesson=qualify((target/'prompt.txt').read_text(),target,store,receipt,
                       json.loads((target/'renderer.json').read_text()),'software',observe_link=observer)
        assert lesson['decision']=='admitted', lesson.get('reason')
        connection=lesson['scene_connection']
        assert connection['decision'] in ('verified','already_verified'),connection
        parent=None
        conversation_id='house-study-'+color
        for idx,prompt in enumerate(['Generate a '+color+' house','make it blue','make it orange']):
            out=args.out/(color+str(idx))
            result=run_scene(prompt,'anpm-only',out,1024,768,store=store.path,
                             parent_run=parent,conversation_id=conversation_id)
            assert result.get('scene_revision') and result['route']=='ANPM only',result
            summary.append(dict(prompt=prompt,source=color,result=result['route'],graph_ms=result['wall_ms'],
                                nodes=(result.get('scene_edit') or {}).get('mesh_id'),
                                revision=result['scene_revision']['revision_id'],
                                parent=result['scene_revision']['parent'], scope=(result.get('scene_connection') or {}).get('scope')))
            parent=out
        for name,question,session,parent_run in [
                ('foreign','make it blue',conversation_id+'other',parent),
                ('empty','make it blue',conversation_id,None),
                ('roof','paint the roof blue',conversation_id,parent),
                ('multiple','make it blue and move the camera',conversation_id,parent)]:
            out=args.out/(color+'-'+name)
            run=run_scene(question,'anpm-enabled',out,1024,768,store=store.path,
                          parent_run=parent_run,conversation_id=session)
            assert run['status']=='deferred' and not (out/'scene.png').exists()
            summary.append(dict(source=color,prompt=question,result=run['route'],reason=run['reason']))
    (args.out/'rows.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    main()
