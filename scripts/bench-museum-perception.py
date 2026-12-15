"""Compare the original OCR, a pixel-verified delimiter, and gold transcription on a frozen museum panel."""
from argparse import ArgumentParser
from contextlib import nullcontext
from dataclasses import asdict
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from time import perf_counter_ns
import tkinter as tk
from unittest.mock import patch

from playwright.sync_api import sync_playwright
import moc_grounded
from moc_grounded_vision import Line
from moc_museum_perception import spatial_ocr
from moc_ram import RamAdmissions


ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT/'benchmarks/grounded/museum-glyphs-v1.json'
FROZEN = 'be1c1d2ebc8be3498f3250e21faa2493ef6144260c821601e633aaed6e6075b4'
OLD = ROOT/'docs/experiments/2026-12-07-grounded-pairs'
ARMS = ['Original OCR', 'Spatial arrow check', 'Gold transcription']


def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def notes(spec):
    rows = [(name+' tab '+mark+' '+title+' - '+body) for (name,title,body),mark in zip(spec['tabs'],spec['marks'])]
    return rows[::-1] if spec.get('reverse_notes') else rows


def paint(page,spec,path):
    # Fixture preparation happens before timing. The executor sees only the raster.
    svg = (ROOT/'benchmarks/six-supported/museum.svg').read_text()
    texts = [spec['title'], spec['tabs'][0][0], spec['tabs'][1][0], *spec['tabs'][0][1:], 'Interaction notes', *notes(spec)]
    import xml.etree.ElementTree as et
    tree = et.fromstring(svg)
    for node,text in zip(tree.iter('{http://www.w3.org/2000/svg}text'),texts):
        node.text = text
    for g in tree.iter('{http://www.w3.org/2000/svg}g'):
        if 'font-family' in g.attrib:
            g.set('font-family',spec['font'])
        if 'font-size' in g.attrib:
            g.set('font-size',str(spec['size']))
    page.set_content(et.tostring(tree,encoding='unicode').replace('ns0:', '').replace(':ns0',''))
    page.locator('svg').screenshot(path=str(path))


def oracle(spec):
    texts=[spec['title'], 'Interaction notes', *notes(spec)]
    return [Line(t,0,600,i*36,i*36+25) for i,t in enumerate(texts)]


def score(page,answer,spec,dest):
    html=answer.partition('```html\n')[2].partition('```')[0]
    (dest/'exhibit.html').write_text(html)
    page.set_content(html)
    checks = {'title': page.get_by_role('heading',name=spec['title'],exact=True).count()==1}
    for name,title,text in reversed(spec['tabs']):
        try:
            page.get_by_role('button',name=name,exact=True).click(timeout=800)
            panel=page.get_by_role('tabpanel').inner_text()
            checks[name] = title in panel and text in panel and all(other[2] not in panel for other in spec['tabs'] if other[0]!=name)
        except Exception:
            checks[name] = False
    page.screenshot(path=str(dest/'render.png'))
    return checks


def experiment(folder):
    if sha256(PANEL.read_bytes()).hexdigest() != FROZEN:
        raise ValueError('Frozen perception panel changed')
    folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError('Choose an empty study directory')
    case_rows=json.loads(PANEL.read_bytes())['cases']
    prior=json.loads((OLD/'run.json').read_bytes())
    prompt=next(x['prompt'] for x in prior['phases']['second'] if x['id']=='fresh-09')
    binding=moc_grounded.bind(prompt)
    store=RamAdmissions(OLD/'pathways')
    hashes=lambda:{p.name:sha256(p.read_bytes()).hexdigest() for p in store.path.glob('*.apm')}
    before=hashes()
    legacy={'id':'earlier-Coastal-Archive','title':'Coastal Archive','tabs':[['Boats','Boathouse','Oak canoe'],['Maps','Chart Room','Sea atlas']],
            'marks':['→','→'],'serve':True}
    records=[]
    win=tk.Tk()
    win.withdraw()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(chromium_sandbox=True)
            ctx=browser.new_context(offline=True,accept_downloads=False,service_workers='block')
            page=ctx.new_page()
            for spec in [legacy,*case_rows]:
                base=folder/spec['id']
                base.mkdir()
                if spec is legacy:
                    png=OLD/'heldout/museum.png'
                else:
                    png=base/'input.png'
                    paint(page,spec,png)
                row={'id':spec['id'],'input_sha256':sha256(png.read_bytes()).hexdigest(),'expected':spec,'arms':{}}
                for arm in ARMS:
                    dest=base/arm.lower().replace(' ','-')
                    dest.mkdir()
                    details=[]
                    def reader(path):
                        if arm=='Gold transcription':
                            return oracle(spec)
                        return spatial_ocr(path,tk.PhotoImage(master=win,file=str(path)),details)
                    context = nullcontext() if arm=='Original OCR' else patch.object(moc_grounded,'read_ocr',reader)
                    start=perf_counter_ns()
                    with context:
                        result,reason=moc_grounded.try_serve(store,binding,image=png)
                    elapsed=(perf_counter_ns()-start)/1e6
                    checks=score(page,result['answer'],spec,dest) if result else {}
                    outcome=('correct page' if spec['serve'] and all(checks.values()) else 'false acceptance') if result else (
                            'missed page' if spec['serve'] else 'correct abstention')
                    row['arms'][arm]={'accepted':bool(result),'outcome':outcome,'reason':reason,'wall_ms':elapsed,
                                      'clicked_page_checks':checks,'glyphs':details,'inkling_positions':0}
                records.append(row)
            browser.close()
    finally:
        win.destroy()
    if before != hashes():
        raise ValueError('A checkpoint changed during perception evaluation')
    report={'panel_sha256':FROZEN,'source_sha256':{p.name:sha256(p.read_bytes()).hexdigest() for p in
        (Path(__file__),ROOT/'scripts/moc_museum_perception.py',ROOT/'scripts/moc_grounded_vision.py')},
        'checkpoint_hashes':before,'earlier_diagnostic':records[0],'fresh_cases':records[1:]}
    save(folder/'results.json',report)
    return report


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    data=experiment(args.output)
    for r in [data['earlier_diagnostic'],*data['fresh_cases']]:
        print(r['id'],[x['outcome'] for x in r['arms'].values()])
