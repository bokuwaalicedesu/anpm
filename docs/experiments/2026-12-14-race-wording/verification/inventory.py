"""Inventory project-owned sources and static import reachability across ANPM entry points."""
import ast, csv
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent
SCRIPTS=ROOT/"scripts"
P={f.stem:f for f in SCRIPTS.glob("*.py")}
R={"serving":["moc_client"], "teaching":["moc_router_cycle","moc_teaching_loop","moc_portable_teaching","moc_portable_server","train-anpm","run-phase3-batch"],
   "sleep":["moc_auto_sleep","moc_sleep_cycle","moc_component_sleep"],"desktop":["path_desktop","moc_memory_desktop","moc_research_desktop"]}
for ns in R.values(): assert all(n in P for n in ns)
imports={}
for n,file in P.items():
    active=set()
    for op in ast.walk(ast.parse(file.read_bytes())):
        if isinstance(op,ast.Import):active.update(a.name.split('.')[0] for a in op.names)
        elif isinstance(op,ast.ImportFrom) and op.module:active.add(op.module.split('.')[0])
    imports[n]=sorted(active & P.keys())
sets={}
for label,roots in R.items():
    reached=set()
    stack=roots[:]
    while stack:
        n=stack.pop()
        if n not in reached:
            reached.add(n)
            stack.extend(imports[n])
    sets[label]=reached
def area(n):
    if n in ("moc_numeric_desktop","moc_grounded_desktop","moc_scene_desktop"):return 'mixed UI and/or runtime adapter; inspect call sites'
    if n in ['moc_client','moc_task_router','moc_conversation','moc_conditional_plan','moc_request_plan','moc_next_concept','moc_sessions','moc_live_router','moc_clarification']:return 'request, routing, conversation and composition'
    if n.endswith(('_view','_desktop')) or n.startswith(('path_viewer','path_desktop','desktop_')):return 'desktop or viewer'
    if n.startswith(('moc_sleep','moc_auto_sleep','moc_component_sleep','moc_dendrite','consolidate-anpm')):return 'consolidation and dendrites'
    if n.startswith(('moc_teacher','moc_teach','moc_connected','moc_curric','moc_training','moc_router','moc_portable')):return 'teacher, curriculum or routing'
    if n.startswith(('moc_ram','moc_admission','moc_context','moc_packed','moc_graph_codec','moc_native_arena')):return 'store, topology or native adapter'
    if n.startswith(('moc_count','moc_repeated')):return 'counting and constraints'
    if n.startswith(('moc_purchase','moc_receipt','moc_retail','moc_money','moc_goods','moc_offer')):return 'purchase and receipt'
    if n.startswith(('moc_event','moc_role','moc_race')):return 'text relationships and events'
    if n.startswith(('moc_scene','moc_grounded','moc_oven','moc_museum')):return 'grounded and scene'
    tags=[label for label,files in sets.items() if n in files]
    if n.startswith(('check-','bench-','audit-','experiment-','probe-','grade-','evaluate-')) and not {'serving','sleep','teaching'}&set(tags):return 'experiment, measurement or verification'
    if not tags and not n.startswith('moc_'):return 'standalone tool, corpus or driver'
    return 'domain, supporting library or additional entry point'
with (OUT/'python-inventory.tsv').open('w') as f:
 w=csv.writer(f,delimiter='\t',lineterminator='\n')
 w.writerow(['path','area','reachable_from','direct_project_imports'])
 for n,path in sorted(P.items()):w.writerow([str(path.relative_to(ROOT)),area(n),','.join(k for k in R if n in sets[k]),','.join(imports[n])])
print(len(P),{k:len(v) for k,v in sets.items()})
with (OUT/'native-inventory.tsv').open('w') as f:
 w=csv.writer(f,delimiter='\t',lineterminator='\n');w.writerow(['path','component'])
 for folder,role in [('src','ANPM native implementation'),('include','ANPM ABI'),('native','teacher/inference integration and diagnostics'),('tests','native regression')]:
  for p in sorted((ROOT/folder).rglob('*')):
   if p.suffix in ('.cpp','.hpp','.cc','.h','.patch'):w.writerow([str(p.relative_to(ROOT)),role])
