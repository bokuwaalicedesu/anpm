"""Teach a named paint relationship from two separately qualified scenes in one chat."""
from hashlib import sha256
from pathlib import Path
import re

from scene_edit_learning import _lineage, _rows
from scene_binding import DIFFUSE_MATERIALS, SCHEMA, _agrees, _rgb, _template_bind, _tokens
from scene_program import emit_scene, material_meshes

FAMILY = "scene.named-paint.v1"


def parent_observation(parent_run, conversation_id, store, width, height):
    if not parent_run or not conversation_id:
        return None
    from scene_revision import load_parent
    revision, _, _ = load_parent(parent_run, conversation_id, store, width, height)
    folder = Path(parent_run)
    if sha256((folder/"scene.mjs").read_bytes()).hexdigest() != revision["module_sha256"]:
        raise ValueError("Changed parent scene module.")
    prompt = (folder/"prompt.txt").read_text()
    if not 0 < len(prompt) <= 4096:
        return None
    return {"revision": revision, "prompt": prompt}


def _owned(descriptor, program, noun, geometry=None):
    candidates = [p for p in descriptor.get("ports", ()) if p["noun"] == noun and
                  (not geometry or p["geometry"] == geometry)]
    if len(candidates) != 1:
        return None
    port = candidates[0]
    meshes = material_meshes(program)
    owners = [m for m in meshes if m["material_id"] == port["material_id"]]
    if (len(owners) != 1 or owners[0]["mesh_id"] != port["mesh_id"] or
            owners[0]["geometry"] != port["geometry"] or owners[0]["material"] not in DIFFUSE_MATERIALS or
            owners[0]["color"] != port["teacher_rgb"]):
        return None
    return owners[0]


def _compare(store, item):
    from scene_revision import _graph, _key, _values
    from scene_pathways import _payload, decode
    parent = item["parent_scene"]
    revision = dict(parent["revision"])
    rev_id = revision.pop("revision_id")
    child_rev = dict(item["child_revision"])
    child_id = child_rev.pop("revision_id")
    if (_key(revision) != rev_id or _key(child_rev) != child_id or
            not revision.get("conversation_id") or revision["conversation_id"] != child_rev["conversation_id"] or
            child_rev.get("parent") not in (None, rev_id) or child_rev.get("request_id") != item["request_id"] or
            (revision["width"], revision["height"]) != (child_rev["width"], child_rev["height"]) or
            set(_tokens(item["prompt"])) & {"new","another","different","if","unless","except","not"}):
        return None
    key = revision["graph_id"]
    child = item["teacher_graph_id"]
    if key == child or key not in item["candidate_ids"] or child_rev.get("graph_id") != child:
        return None
    descriptor, program = _graph(store, key)
    new_desc, new_program = _graph(store, child)
    old_ctx, _, _ = decode(_payload(store, key))
    new_ctx, _, _ = decode(_payload(store, child))
    evidence = store.lookup(new_ctx)["provenance"]
    if (descriptor.get("schema") != SCHEMA or new_desc.get("schema") != SCHEMA or
        sha256(program).hexdigest() != revision["source_id"] or sha256(new_program).hexdigest() != child_rev["source_id"] or
        program == new_program or _lineage(_rows(program)) == _lineage(_rows(new_program)) or
        new_ctx["source_context"] != sha256(item["prompt"].encode()).hexdigest() or
        evidence.get("teacher_request_id") != item["teacher_id"] or
        evidence.get("teacher_module_sha256") != item["teacher_module_sha256"] or
        child_rev["module_sha256"] != item["teacher_module_sha256"] or
        evidence.get("original_png_sha256") != item["teacher_png"] or child_rev["png_sha256"] != item["teacher_png"] or
        evidence.get("reconstructed_png_sha256") != item["teacher_png"]):
        return None
    previous = _values(descriptor, revision["overrides"])
    parent_digest = sha256(emit_scene(program, previous).encode()).hexdigest()
    if parent_digest != revision["module_sha256"] and (
            previous or store.lookup(old_ctx)["provenance"].get("teacher_module_sha256") != revision["module_sha256"]):
        return None
    before = _template_bind(_tokens(parent["prompt"]), descriptor)
    child_words = _tokens(item["prompt"])
    # "Make the same studio ..." explicitly refers to the previous composition.
    # All other tokens still have to bind to the complete previous scene descriptor.
    old_words = _tokens(parent["prompt"])
    if (child_words[:3] == ["<render>", "the", "same"] and
            old_words[:2] in (["<render>", "a"], ["<render>", "an"])):
        child_words = old_words[:2] + child_words[3:]
    after = _template_bind(child_words, descriptor)
    if before != previous or after is None:
        return None
    edits = [p for p in descriptor["ports"] if previous.get(p["material_id"],p["teacher_rgb"]) !=
             after.get(p["material_id"],p["teacher_rgb"])]
    if len(edits) != 1:
        return None
    target, = edits
    noun = target["noun"]
    new_port = next((p for p in new_desc["ports"] if p["noun"] == noun), None)
    if not new_port:
        return None
    hue = new_port["wording"][-1].split("-")[-1]
    wanted = after.get(target["material_id"], target["teacher_rgb"])
    first = _owned(descriptor,program,noun)
    second = _owned(new_desc,new_program,noun,target["geometry"])
    if not first or not second or not _agrees(hue,wanted) or not _agrees(hue,second["color"]):
        return None
    return noun, descriptor, program, new_desc, new_program, first, second


def teach(item, store, nominate):
    if not item.get("parent_scene") or not item.get("child_revision") or not item.get("qualified"):
        return None
    try:
        pair = _compare(store, item)
    except (KeyError, TypeError, ValueError, OSError):
        pair = None
    def refused(message):
        return dict(decision="withheld", reason=message, rules=[])
    if pair is None:
        # Other existing verifiers can still examine this observation independently.
        return None
    noun, old_desc, old_graph, new_desc, new_graph, source, target = pair
    ports = sorted(set(p["noun"] for p in old_desc["ports"]) & set(p["noun"] for p in new_desc["ports"]))
    distractors = [n for n in ports if n != noun]
    if not distractors:
        return refused("A second qualified target is required for a wrong-object check.")
    choices = [n.upper()+"_COLOR" for n in ports] + ["OTHER"]
    def intent(query):
        return nominate("Identify the one object whose surface color the user wants to change. "
                        "Choose OTHER for a mixture of geometry and color edits, a missing referent, or a new object. "
                        + query + "\nOptions: "+", ".join(choices), choices)
    request = intent("\nPrevious request: "+item["parent_scene"]["prompt"]+"\nUpdated request: "+item["prompt"])
    distractor = distractors[0]
    alt = intent(f"\nInstruction: Change only the {distractor} to cyan. Leave the {noun} untouched.")
    def scope(query):
        return nominate("Read the instruction. A COLOR answer means it requests exactly one material color and nothing else. "
                        "An EXTRA answer means it ALSO asks to move the camera, move an object or change any other visual property. "
                        "Does the instruction request COLOR or EXTRA? Instruction: "+query, ["COLOR","EXTRA"])
    single = scope(f"Change only the {noun} to blue.")
    mixed = scope(f"Paint the {noun} red and change the camera to an overhead view.")
    def mesh_choice(graph):
        rows = material_meshes(graph)
        options = [f"M{r['mesh_id']}" for r in rows]+["NONE"]
        if len(options) > 41:
            return "NONE"
        inventory = " ".join(f"M{r['mesh_id']}: {r['object'] or '(unnamed)'}, {r['geometry']}." for r in rows)
        return nominate("Each numbered row gives an object and its geometry. "+inventory+
                        f" Which row explicitly describes the {noun}? Answer just its row ID. "
                        "Choose NONE if there is no unique row.", options)
    orig_mesh = mesh_choice(old_graph)
    changed_mesh = mesh_choice(new_graph)
    votes = dict(request=request, wrong_object=alt, single=single, multiple=mixed, original_mesh=orig_mesh, changed_mesh=changed_mesh)
    if (request != noun.upper()+"_COLOR" or alt != distractor.upper()+"_COLOR" or single != "COLOR" or mixed != "EXTRA" or
            orig_mesh != f"M{source['mesh_id']}" or changed_mesh != f"M{target['mesh_id']}"):
        return {**refused("Teacher nominations disagreed with the requested property, target, or control."),"votes":votes}
    key = sha256((FAMILY+"\0"+noun).encode()).hexdigest()
    parent_key = item["parent_scene"]["revision"]["graph_id"]
    rule = dict(kind="scene", family=FAMILY,key=key,label=target["geometry"],noun=noun,
                sources=[parent_key,item["teacher_graph_id"]])
    return dict(decision="verified",rules=[rule],reason="One named diffuse color role verified across two source graphs.",
                votes=votes,source_endpoint=source,changed_endpoint=target,parent_graph=parent_key,
                child_graph=item["teacher_graph_id"],property="material.color")


def named_link(store, graph_id, program, prompt):
    from scene_revision import _EDIT
    match = _EDIT.fullmatch(prompt.strip())
    if not match:
        return None
    name = re.fullmatch(r"(?:the|this|that) ([a-z]+)",match["target"].casefold())
    if not name or _rgb(match["rgb"].casefold()) is None:
        return None
    return certified_link(store,graph_id,program,name[1])


def certified_link(store, graph_id, program, noun):
    from moc_router_cycle import active_model
    from scene_revision import _graph
    bank = active_model(store)
    candidates = [r for r in bank["rules"] if r.get("family") == FAMILY and r.get("noun") == noun]
    if len(candidates) != 1:
        return None
    rule, = candidates
    try:
        for source in rule["sources"]:
            _graph(store,source)
        desc, current = _graph(store,graph_id)
        if current != program:
            return None
        mesh = _owned(desc,program,noun,rule["label"])
    except (ValueError, OSError, KeyError):
        return None
    if not mesh:
        return None
    return dict(noun=noun,relation=FAMILY,mesh_id=mesh["mesh_id"],material_id=mesh["material_id"],
                geometry=mesh["geometry"],rule=rule["key"],router_generation=bank["generation"],
                scope="verified on separate scene graphs")
