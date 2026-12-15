"""Qualify a scoped connection between a primary scene concept and its paint material."""
from collections import Counter
from hashlib import sha256
import json
from math import prod
from pathlib import Path
import re
import struct
import tempfile

from moc_ram import ensure_dir
from moc_router_cycle import _native, _save, _lock
from moc_teaching_loop import _publish
from scene_binding import DIFFUSE_MATERIALS, _agrees, _rgb, learn as bind_scene
from scene_program import emit_scene, inspect_scene, material_meshes

DOMAIN = "scene_generation"
_PREFIX = re.compile(r"(?:generate|create|draw|render|make|show)\s+(?:a|an)\s+"
                     r"(?P<color>#[0-9a-f]{6}|[a-z]+)\s+(?P<noun>[a-z]{2,32})"
                     r"(?:\s+with\s+[^.!?]{1,120})?[.!]?\Z", re.I)
_LITERAL = re.compile(r"\bcolor\s*:\s*(0x[0-9a-f]{6})\b", re.I)


def subject(prompt):
    m = _PREFIX.fullmatch(prompt.strip())
    if not m or _rgb(m['color'].lower()) is None:
        return None
    noun = m['noun'].lower()
    if len(re.findall(r'\b'+re.escape(noun)+r's?\b',prompt.lower())) != 1:
        return None
    return noun, m['color'].lower()


def relation_for(noun):
    return "primary-paint." + noun + ".v1"


def _base(store):
    return Path(store.path) / 'scene-edit-links-v1'


def _file(store, name):
    return _base(store) / (sha256(name.encode()).hexdigest()+'.json')


def read_record(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def _rows(program):
    graph = inspect_scene(program)
    nodes = graph["nodes"]
    rows = []
    for row in graph['ports']:
        geom = nodes[nodes[row['mesh_id']]['inputs'][0]['ref']]
        dimensions = geom['inputs']
        # A comparable dimension score is meaningful only within one primitive family.
        extent = prod(dimensions[:3]) if geom['primitive']=='BoxGeometry' and len(dimensions)>=3 else None
        rows.append(dict(row, dimensions=dimensions, volume=extent))
    return rows


def _lineage(rows):
    """Colors, mesh labels, ordering, camera and illumination do not create a new family."""
    owners = Counter(row['material_id'] for row in rows)
    shapes = sorted((row['geometry'],row['dimensions'],owners[row['material_id']]) for row in rows)
    return sha256(json.dumps(shapes,separators=(',',':')).encode()).hexdigest()


def _select(rows, selector):
    candidates = [r for r in rows if r['geometry']==selector['geometry'] and r['material'] in DIFFUSE_MATERIALS]
    if len(candidates) == 1:
        return candidates[0]
    if (selector['rule']!='largest_volume' or not candidates
            or any(type(r['volume']) not in (float,int) or r['volume']<=0 for r in candidates)):
        return None
    largest=max(r['volume'] for r in candidates)
    winners=[r for r in candidates if r['volume']==largest]
    return winners[0] if len(winners)==1 else None


def _induce(rows, target):
    for criterion in ('unique_geometry','largest_volume'):
        selector={'geometry':target['geometry'], 'rule':criterion}
        if _select(rows,selector)==target:
            return selector
    return None


def ask_models(prompt, source, program):
    rows = _rows(program)
    if len(rows)>40:
        raise ValueError("Too many candidate parts for a single nomination")
    scene = '\n'.join(f"M{r['mesh_id']} object={r['object'] or '(unnamed)'} geometry={r['geometry']} "
                      f"size={r['dimensions']} paint=#{r['color']:06x}" for r in rows)
    options = [f"M{r['mesh_id']}" for r in rows]+["UNCLEAR"]
    question = (f"The request was {prompt!r}. For an edit of the main object's primary exterior color, "
                "which ONE mesh supplies the principal surface? Exclude trim, accessories, windows, roof "
                "and surroundings. Answer UNCLEAR if several primary surfaces would be needed.\n"+scene)
    primary = _native(question, options)
    literals = list(dict.fromkeys(m[1].lower() for m in _LITERAL.finditer(source)))
    if not literals or len(literals)>40 or len(source)>10000:
        raise ValueError("Source paint could not be independently checked")
    reverse = (f"Inspect this original model-generated Three.js program for {prompt!r}. Which original "
               "color literal paints the main object's body or exterior walls? Keep details, roof, trim and "
               "surroundings untouched. Answer UNCLEAR for ambiguous ownership or multiple paints. "
               "Select the exact literal.\n"+source)
    secondary = _native(reverse,literals+['UNCLEAR'])
    return [dict(observation, question=q) for observation,q in ((primary,question),(secondary,reverse))]


def _validated_receipts(observations):
    from moc_router_unanswered import completion_issue
    if (len(observations)!=2 or any(completion_issue(r) for r in observations)
            or observations[0]['id']==observations[1]['id']
            or observations[0].get('teacher_provider')!=observations[1].get('teacher_provider')):
        raise ValueError('Two independent completed teacher choices are required')


_HEADER = struct.Struct(">4sHH4B")


def _pack_link(link):
    strings = [link[k].encode() for k in ('noun','geometry','teacher_request_id','generation_teacher_id')]
    if any(not s or len(s)>255 for s in strings):
        raise ValueError('Invalid scene relationship label or receipt ID')
    return _HEADER.pack(b'SPT1',link['mesh_id'],link['material_id'],*(len(s) for s in strings))+b''.join(strings)


def _unpack_link(raw,source_id):
    import zlib
    if len(raw)<_HEADER.size+4 or zlib.crc32(raw[:-4]) != int.from_bytes(raw[-4:],'little'):
        raise ValueError('Invalid scene relationship checksum')
    magic, mesh, material, *lengths = _HEADER.unpack_from(raw)
    if magic!=b'SPT1' or _HEADER.size+sum(lengths)+4!=len(raw):
        raise ValueError('Invalid scene relationship record')
    pos = _HEADER.size
    labels = []
    for count in lengths:
        labels.append(raw[pos:pos+count].decode())
        pos += count
    noun,geometry,teacher,generation = labels
    return dict(source_id=source_id, noun=noun, relation=relation_for(noun), mesh_id=mesh, material_id=material,
                geometry=geometry, teacher_request_id=teacher, generation_teacher_id=generation)


def active_link(store, source_id):
    from moc_teaching_loop import claim_status
    path=_file(store,source_id)
    binary=path.with_suffix('.bin')
    try:
        stat=binary.stat()
        version=sha256(bytes.fromhex(source_id)+struct.pack('>QQQ',stat.st_ino,stat.st_mtime_ns,stat.st_size)).digest()
        raw=store.read_auxiliary('scene_edit_links', version, binary.read_bytes)
        link=_unpack_link(raw,source_id)
    except FileNotFoundError:
        link=read_record(path)
    if not link:
        return None
    state=claim_status(store,DOMAIN,link['relation'],source_id)
    return {**link,'scope':state['scope'],'claim_id':state['claim_id']} if state.get('active') else None


def teach(store, prompt, original, program, reference, backend, *, render, receipt, observe=ask_models):
    part = subject(prompt)
    if not part:
        return None
    # Two desktop workers can finish their first lesson at the same time.
    # Serialize the seed and dependent challenges for that single relation.
    with _lock(_file(store, relation_for(part[0])).with_suffix(".lock")):
        return _teach(store, prompt, original, program, reference, backend, render=render, receipt=receipt,
                      observe=observe)


def _teach(store, prompt, original, program, reference, backend, *, render, receipt, observe):
    """Freeze a possible cross-source prediction, then ask two differently grounded questions."""
    from moc_teaching_loop import freeze_challenge, record_trial
    part=subject(prompt)
    if not part:
        return None
    noun, hue=part
    source_id=sha256(program).hexdigest()
    old=active_link(store,source_id)
    if old and old['noun'] != noun:
        return {'decision':'withheld','reason':'This source has a differently named primary role.'}
    if old:
        return {**old,"decision":"already_verified","teacher_calls":[]}
    directory=_base(store)
    ensure_dir(directory)
    relation=relation_for(noun)
    seed=read_record(_file(store, relation))
    rows=_rows(program)
    candidate=_select(rows,seed['selector']) if seed else None
    challenge=prediction=None
    lineage = _lineage(rows)
    if seed and seed.get('lineage') and seed['lineage'] != lineage and seed['source_id']!=source_id and candidate:
        prediction=dict(rule=seed['selector'],mesh_id=candidate['mesh_id'],material_id=candidate['material_id'])
        challenge=freeze_challenge(store,domain=DOMAIN,relation=relation,source_id=source_id,prediction=prediction)
    original_source=(original/'scene.mjs').read_text()
    observations=observe(prompt,original_source,program)
    _validated_receipts(observations)
    first,second=observations
    answer=first['answer'].strip()
    target=next((r for r in rows if answer==f"M{r['mesh_id']}"),None)
    reason=None
    if target is None or target['material'] not in DIFFUSE_MATERIALS:
        reason='Teacher could not identify a single primary mesh'
    elif Counter(r['material_id'] for r in rows)[target['material_id']]!=1:
        reason='The proposed paint is shared with another reachable mesh'
    elif second['answer'].lower().strip()!=f"0x{target['color']:06x}" or not _agrees(hue,target['color']):
        reason="The independent original-source paint and requested appearance disagree with the mesh"
    matches=[m for m in _LITERAL.finditer(original_source) if m[1].lower()==second['answer'].strip().lower()]
    if len(matches)!=1:
        reason='Original paint has no unique source location for an independent edit'
    evidence={"source_prompt":prompt, "generation_teacher_id":receipt["teacher_request_id"],
              "graph_source":source_id, "lineage":lineage, "teacher_calls":observations}
    if prediction:
        evidence['prediction']=prediction
    target_ok=protected=False
    if reason is None:
        index=target['material_id']
        probe_color=0x1d63cf if target['color']!=0x1d63cf else 0xd34a31
        match=matches[0]
        edited=original_source[:match.start(1)]+f'0x{probe_color:06x}'+original_source[match.end(1):]
        with tempfile.TemporaryDirectory(prefix='scene-port-check-') as tmp:
            digests=[]
            for name,src in (('source',edited),('graph',emit_scene(program,{index:probe_color}))):
                d=Path(tmp)/name
                d.mkdir()
                f=d/'scene.mjs'
                f.write_text(src)
                rendering=render(f,d,receipt['width'],receipt['height'],backend)
                if rendering['scene']!=reference['scene']:
                    raise ValueError('Scene structure changed during material intervention')
                digests.append(sha256((d/'scene.png').read_bytes()).hexdigest())
        base=sha256((original/'scene.png').read_bytes()).hexdigest()
        target_ok=digests[0]!=base
        protected=digests[0]==digests[1]
        evidence.update(original_png=base, source_intervention_png=digests[0], graph_intervention_png=digests[1],
                        mesh_id=target['mesh_id'], material_id=index)
    match_pred=prediction is None or (target is not None and target['mesh_id']==prediction['mesh_id']
                                      and target['material_id']==prediction['material_id'])
    checks={'target':target_ok,'control':protected,'transfer_prediction':match_pred}
    trial=record_trial(store, domain=DOMAIN,relation=relation,source_id=source_id,teacher_id=first['id'],
                       checks=checks,challenge=challenge,evidence=evidence)
    if not trial['active'] or not all(checks.values()):
        return dict(decision='withheld',reason=reason or "The prediction or independent image check failed",
                    scope=trial['scope'], teacher_calls=observations,checks=checks,claim_id=trial['claim_id'])
    selector=_induce(rows,target)
    link=dict(source_id=source_id, noun=noun, relation=relation, mesh_id=target['mesh_id'],
              material_id=target['material_id'], geometry=target['geometry'],claim_id=trial['claim_id'],
              teacher_request_id=first['id'], generation_teacher_id=receipt['teacher_request_id'])
    _publish(_file(store,source_id).with_suffix('.bin'),_pack_link(link))
    if not seed and selector:
        _save(_file(store,relation),dict(source_id=source_id, lineage=lineage, selector=selector))
    return {**link,'decision':'verified','scope':trial['scope'],'teacher_calls':observations,
            'checks':checks,'prediction':prediction,'challenge':challenge}


def descriptor_for_link(prompt, program, connection):
    rows = material_meshes(program)
    aliased = [dict(row,object=connection['noun']) if row['mesh_id']==connection['mesh_id'] else row
               for row in rows]
    descriptor=bind_scene(prompt,aliased)
    if not descriptor or len(descriptor['ports'])!=1 or descriptor['ports'][0]['material_id']!=connection['material_id']:
        return None
    port=descriptor['ports'][0]
    port['object']=next(r['object'] for r in rows if r['mesh_id']==connection['mesh_id'])
    port['grounding']='teacher_checked_source_and_mesh'
    return descriptor
