"""Session-scoped scene revisions and edits executed on verified material ports."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter
from uuid import uuid4

from scene_binding import _rgb
from scene_edit_learning import active_link
from scene_pathways import _payload, decode
from scene_program import emit_scene, material_meshes

_DIGEST = re.compile('[a-f0-9]{64}')
_EDIT = re.compile(r"(?:please\s+)?(?:make|paint|repaint|recolou?r|turn|change|set)\s+"
                   r"(?:(?:just|only)\s+)?(?P<target>it|this|that|its colou?r|the colou?r|"
                   r"(?:the|this|that)\s+[a-z]+)(?:'s colou?r)?\s+(?:to\s+)?"
                   r"(?P<rgb>#[0-9a-f]{3}(?:[0-9a-f]{3})?|[a-z]+)[.!]?", re.I)


def _key(revision):
    raw=json.dumps(revision,sort_keys=True,separators=(',',':')).encode()
    return sha256(raw).hexdigest()


def _graph(store,key):
    if not isinstance(key,str) or not _DIGEST.fullmatch(key):
        raise ValueError('Invalid source graph reference')
    ctx,descriptor,program=decode(_payload(store,key))
    marker=store.lookup_execution(ctx)
    if not marker or marker['program']!=['execute_scene_ir',key]:
        raise ValueError('Source scene no longer has an admitted graph')
    return descriptor, program


def _values(descriptor, overrides):
    permitted={row['material_id'] for row in descriptor['ports']}
    if not isinstance(overrides,list):
        raise ValueError("Invalid material values in the parent revision")
    values={}
    for row in overrides:
        if not isinstance(row,dict):
            raise ValueError('Invalid material value')
        index,rgb=row.get('material_id'),row.get('rgb')
        if (type(index) is not int or index not in permitted or index in values
                or type(rgb) is not int or not 0<=rgb<=0xffffff):
            raise ValueError('Parent material values exceed the source graph contract')
        values[index]=rgb
    return values


def seal(store, out, receipt, conversation_id, learning=None, parent_revision=None):
    """Anchor an installed graph and its actual published PNG to this conversation."""
    key=(learning or {}).get('graph_id') or (receipt.get('scene') or {}).get('graph_id')
    if not key or not conversation_id or not (out/'scene.png').is_file():
        return
    if not isinstance(conversation_id,str) or not 1<=len(conversation_id)<=128:
        raise ValueError('Invalid conversation identifier')
    desc,program=_graph(store,key)
    overrides=(receipt.get('scene') or {}).get('overrides',[])
    _values(desc,overrides)
    source_id=sha256(program).hexdigest()
    link=active_link(store,source_id)
    set_revision(out, receipt, conversation_id, key, source_id, overrides, parent_revision)
    if link:
        receipt.setdefault('scene_connection',link)


def set_revision(out, receipt, conversation_id, graph_id, source_id, overrides, parent_revision):
    revision={'schema':1, 'graph_id':graph_id, 'source_id':source_id, 'conversation_id':conversation_id,
              'request_id':receipt['request_id'], 'parent':parent_revision, 'width':receipt['width'],
              'height':receipt['height'], 'overrides':overrides, 'module_sha256':receipt['module_sha256'],
              'png_sha256':sha256((out/'scene.png').read_bytes()).hexdigest()}
    receipt['scene_revision']={**revision,'revision_id':_key(revision)}


def read_revision(parent_run, conversation_id, width, height):
    if not parent_run or not conversation_id:
        raise ValueError('Which image should I edit? Generate or select a scene in this conversation.')
    folder=Path(parent_run)
    try:
        old=json.loads((folder/'inference.json').read_text()).get('scene_revision')
    except (OSError, ValueError) as exc:
        raise ValueError('The parent scene receipt is unavailable.') from exc
    if not isinstance(old,dict) or old.get('conversation_id')!=conversation_id:
        raise ValueError('Which image should I edit? This conversation has no matching parent scene.')
    revision=dict(old)
    key=revision.pop('revision_id',None)
    if (revision.get('schema') != 1 or _key(revision)!=key or
            sha256((folder/'scene.png').read_bytes()).hexdigest()!=revision.get('png_sha256')):
        raise ValueError('The parent scene revision or its PNG failed the integrity check.')
    if [width,height]!=[revision.get('width'),revision.get('height')]:
        raise ValueError('A color edit requires the source canvas dimensions.')
    return old


def load_parent(parent_run, conversation_id, store, width, height):
    revision=read_revision(parent_run,conversation_id,width,height)
    if not revision.get('graph_id'):
        raise ValueError('That image was rendered with learning bypassed and has no qualified graph.')
    desc,program=_graph(store,revision['graph_id'])
    if sha256(program).hexdigest()!=revision['source_id']:
        raise ValueError('The referenced program differs from the original lesson.')
    return revision,program,_values(desc,revision['overrides'])


def restated_material(store, prompt, width, height, parent_run, conversation_id):
    """Bind a full description to the previous rendering when only one paint port changes."""
    from scene_binding import SCHEMA, _template_bind, _tokens

    if not parent_run or not conversation_id:
        return None
    words = _tokens(prompt)
    if not words or set(words).intersection({"new", "fresh", "another", "different", "if", "unless", "not", "except"}):
        return None
    try:
        parent = read_revision(parent_run, conversation_id, width, height)
        descriptor, program = _graph(store, parent["graph_id"])
        if descriptor.get("schema") != SCHEMA or sha256(program).hexdigest() != parent["source_id"]:
            return None
        # Consume every non-material token, including poses, sizes, camera and background.
        current = _template_bind(words, descriptor)
        if current is None:
            return None
        previous = _values(descriptor, parent["overrides"])
        original_module = (Path(parent_run)/"scene.mjs").read_bytes()
        if sha256(original_module).hexdigest() != parent["module_sha256"]:
            return None
        owners = material_meshes(program)
        changes = []
        for port in descriptor["ports"]:
            key = port["material_id"]
            base = port["teacher_rgb"]
            before, after = previous.get(key, base), current.get(key, base)
            if before == after:
                continue
            uses = [mesh for mesh in owners if mesh["material_id"] == key]
            if len(uses) != 1 or uses[0]["mesh_id"] != port["mesh_id"] or uses[0]["color"] != base:
                return None
            changes.append(dict(material_id=key, mesh_id=port["mesh_id"], noun=port["noun"],
                                before_rgb=before, after_rgb=after))
        if len(changes) > 1:
            return None
        evidence = dict(kind="conversation_material_template", parent_revision=parent["revision_id"],
                        changed_ports=changes, preserved_ports=len(descriptor["ports"])-len(changes))
        if changes:
            from scene_edit_feedback import certified_link
            learned = certified_link(store, parent["graph_id"], program, changes[0]["noun"])
            if learned and learned["material_id"] == changes[0]["material_id"]:
                evidence.update(verified_role=learned, role_required=False)
        return parent["graph_id"], program, current, evidence
    except (ValueError, KeyError, OSError):
        # An unusable revision has no authority over a standalone scene request.
        return None


def parse_edit(prompt, noun):
    m=_EDIT.fullmatch(prompt.strip())
    if not m or _rgb(m['rgb'].lower()) is None:
        raise ValueError('Specify one target and one supported color for this edit.')
    target=m['target'].lower()
    if target not in {'it','this','that','its color','its colour','the color','the colour',
                       'the '+noun,'this '+noun,'that '+noun}:
        raise ValueError(f'The requested target “{target}” has no verified paint connection in this scene. The learned connection covers the {noun}.')
    return _rgb(m['rgb'].lower())


def edit(prompt, mode, out, width, height, backend, store, parent_run, conversation_id, *, render, save, source_only=False):
    out.mkdir(parents=True,exist_ok=False)
    (out/'prompt.txt').write_text(prompt)
    (out/'request.txt').write_text(prompt)
    result={'mode':mode,'request_id':uuid4().hex,'started':datetime.now(timezone.utc).isoformat(),
            'width':width,'height':height,'prompt_positions':0,'decode_positions':0}
    started=perf_counter()
    try:
        parent,program,values=load_parent(parent_run,conversation_id,store,width,height)
        from scene_edit_feedback import named_link
        import scene_preservation
        binding=scene_preservation.candidate(store,parent['graph_id'],program,prompt)
        teacher=None
        preservation=None
        if binding:
            rule=scene_preservation.learned(store,binding)
            if not rule:
                def record_observation(vote):
                    result.setdefault("teacher_probes",[]).append({
                        k:vote[k] for k in ("teacher_id","teacher_provider","teacher_answer","teacher_finish",
                                          "prompt_positions","decode_positions")})
                    result["prompt_positions"]+=vote["prompt_positions"]
                    result["decode_positions"]+=vote["decode_positions"]
                teacher=scene_preservation.observe(prompt,mode,binding,record_observation)
                if not teacher:
                    raise ValueError('No verified wording connects the requested unchanged object to this edit.')
            link=binding["paint"]
            value=binding["rgb"]
            preservation={**{k:binding[k] for k in ("protected_target","protected_mesh_id","protected_material_id",
                                                   "protected_geometry","surface")},
                          "rule":rule["key"] if rule else None,
                          "source":"connected teacher" if teacher else "learned router"}
        else:
            link=named_link(store,parent['graph_id'],program,prompt) or active_link(store,parent['source_id'])
            if not link:
                raise ValueError('The source scene has no verified connection to a primary editable material.')
            value=parse_edit(prompt,link['noun'])
        owners=[r for r in material_meshes(program) if r['material_id']==link['material_id']]
        if len(owners)!=1 or owners[0]['mesh_id']!=link['mesh_id']:
            raise ValueError('The learned material is no longer exclusive to the qualified mesh.')
        values[link['material_id']]=value
        overrides=[{'material_id':idx,'rgb':rgb} for idx,rgb in sorted(values.items())]
        module=emit_scene(program,values)
        (out/'scene.mjs').write_text(module)
        (out/'answer.txt').write_text(module)
        details={**link,'parent_revision':parent['revision_id'],'connection':link['relation'],
                 'target':link['noun'],'overrides':overrides,'teacher_calls':0}
        result.update(wall_ms=(perf_counter()-started)*1000, route='ANPM only', engine_route='moc',
                      status='generated', admission='hit', scene={'graph_id':parent['graph_id'],'overrides':overrides},
                      module_sha256=sha256(module.encode()).hexdigest(), scene_edit=details,
                      stages=[{'name':'scene_edit','label':'Follow verified paint connection',
                               'status':'hit','details':details}])
        if preservation:
            details["preservation"]=preservation
        if teacher:
            details["teacher_calls"]=2
            result.update(route="ANPM + Inkling",engine_route="hybrid",admission="teacher-assisted",
                          teacher_request_id=teacher["teacher_id"],finish_reason=teacher["teacher_finish"])
        if not source_only:
            render(out/'scene.mjs',out,width,height,backend)
            seal(store,out,result,conversation_id,parent_revision=parent['revision_id'])
            if teacher:
                # A zero-delay worker can verify the sealed child before enqueue returns.
                save(out/'inference.json', result)
                try:
                    result["router_feedback"]=scene_preservation.enqueue(store,prompt,result,teacher,parent,binding,parent_run,out)
                except (OSError, ValueError, RuntimeError) as exc:
                    result["router_feedback"]={"decision":"unavailable","reason":str(exc)}
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        rendered='scene_edit' in result
        result.update(status='failed' if rendered else 'deferred',reason=str(exc),
                      engine_route='error' if rendered else 'deferred',
                      route=('Render error' if rendered else
                             'ANPM + Inkling deferred' if result.get("teacher_probes") else 'ANPM deferred'))
        if rendered:
            result['error']=str(exc)
            raise
    finally:
        result.setdefault('wall_ms',(perf_counter()-started)*1000)
        save(out/'inference.json',result)
    return result
