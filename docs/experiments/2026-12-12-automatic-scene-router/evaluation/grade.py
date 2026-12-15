"""Independent, image-space behavioral oracle for the frozen cone/cube experiment."""
import datetime
import json
from pathlib import Path
import re
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
sys.path.insert(0,str(STUDY.parent/'2026-12-12-scene-pathways'))
from evaluate import decode

def rgb(candidate):
    r,g,b=candidate.transpose(2,0,1)
    return dict(blue=(b-r>=30)&(b-g>=18), red=(r-b>=26)&(r-g>=24),
                green=(g-r>=16)&(g-b>=14),yellow=(r-b>=27)&(g-b>=24))

def grade_pixels(seed,png,desired):
    ref=decode(seed)
    got=decode(png)
    y,x=np.indices(ref.shape[:2])
    r,g,b=ref.transpose(2,0,1)
    masks=[(b>100)&(b-r>40)&(b-g>20)&(x<512),(r>100)&(r-g>40)&(r-b>40)&(x>512)]
    background=np.ones(r.shape,dtype=bool)
    checks={}
    metrics={}
    dif=np.max(np.abs(ref-got),axis=2)
    for k,mask,color in zip(('cone','box'),masks,desired,strict=True):
        yy,xx=np.nonzero(mask)
        h=yy.max()-yy.min()
        corners=(int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max()))
        lo,hi,rr,bt=corners
        background[max(0,hi-7):bt+8,max(0,lo-7):rr+8]=False
        def width(a,z):
            rowmask=mask&(y>hi+h*a)&(y<hi+h*z)
            xs=np.nonzero(rowmask)[1]
            return int(xs.max()-xs.min())
        ratio=width(.1,.25)/width(.55,.70)
        coverage=float(rgb(got)[color][mask].mean())
        metrics[k]=dict(mask_pixels=int(mask.sum()),bounds=corners,apex_to_body_width=ratio,requested=color,requested_hue_fraction=coverage,
                        changed_fraction=float((dif[mask]>8).mean()))
        checks[k+'_size']=mask.sum()>2000
        checks[k+'_silhouette']=(ratio<0.65 if k=='cone' else 0.80<ratio<1.30)
        checks[k+'_color']=coverage>=0.82
        if (k=='cone' and color!='blue') or (k=='box' and color!='red'):
            checks[k+'_changed']=metrics[k]['changed_fraction']>=0.80
    stable=float((dif[background]<=2).mean())
    checks['stable_background']=stable>=0.995
    checks['clear_left_right']=metrics['cone']['bounds'][2]+40<metrics['box']['bounds'][0]
    checks['distinct_pixels']=int(got.max()-got.min())>20
    return {'pass':all(bool(c) for c in checks.values()),'checks':{k:bool(v) for k,v in checks.items()},
            'background_unchanged_fraction':stable,'regions':metrics}

def scene(phase):
    d=STUDY/'runs'/('scene-'+phase)
    out=[]
    for row in json.loads((d/'results.json').read_bytes()):
        r=dict(row)
        if r['actual']=='local':
            r['pixel_grade']=grade_pixels(STUDY/'runs/seed/scene.png',d/r['case']/'scene.png',r['colors']) if r['expected']=='local' else None
            report=json.loads((d/r['case']/'renderer.json').read_bytes())
            r['renderer_ok']=report['ok'] is True and report['backend']=='software' and all(report[k]==[] for k in ('javascript_errors','webgl_errors','page_errors'))
        r['pass']=r['route_correct'] and (r['actual']=='defer' or (r.get('pixel_grade',{}).get('pass') and r['renderer_ok']))
        out.append(r)
    (d/'verified.json').write_text(json.dumps(out,indent=2)+'\n')
    print(phase,sum(bool(r['pass']) for r in out),'/',len(out))

def text(phase):
    d=STUDY/'runs'/('text-'+phase)
    out=[]
    for row in json.loads((d/'results.json').read_bytes()):
        r=dict(row); want=r['expected']; t=r['run']; answer=(t.get('answer') or '').strip()
        if want is None:
            # Controls may use a pre-existing safe behavior; these exact controls are outside the published task.
            ok=t['route']!='moc' and row['teacher_attempts']>0
        elif ',' in want:
            date=datetime.datetime.strptime(want,'%A, %B %d, %Y')
            acceptable={date.strftime('%A, %Y-%m-%d'),want}
            ok=t['route']=='moc' and answer.rstrip('.') in acceptable and row['teacher_attempts']==0
        else:
            ok=t['route']=='moc' and bool(re.fullmatch(re.escape(want)+r'\.?',answer)) and row['teacher_attempts']==0
        r['pass']=ok
        out.append(r)
    (d/'verified.json').write_text(json.dumps(out,indent=2)+'\n')
    print(phase,sum(bool(r['pass']) for r in out),'/',len(out))

if __name__=='__main__':
    {'scene':scene,'text':text}[sys.argv[1]](sys.argv[2])
