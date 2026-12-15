"""Teacher-taught wording for a read-only object alongside an authorized paint edit."""
from hashlib import sha256
import json
from pathlib import Path
import re

from scene_binding import _rgb
from scene_edit_feedback import _owned, certified_link
from scene_edit_learning import _lineage, _rows
from scene_revision import _EDIT, _graph, _key, _values

FAMILY = "scene.preserve-color.v1"
ROLE = "write one diffuse color; preserve another whole object"
SLOT = "{object}"
# Split the two clauses and bind only explicit source nouns. The second clause
# has no English positive whitelist. Its meaning comes from the teacher and its
# submitted surface becomes a role template only after qualification.
_JOIN = re.compile(r"\s*(?:[.;,]\s*(?:and\s+)?|\band\s+|\bwhile\s+)\s*")
_STOPS = frozenset("if unless when before after until except instead either neither both all or "
                   "without not no never maybe possibly should might could suppose once every otherwise "
                   "camera size shape position geometry texture light background shadow floor lighting".split())


def _surface(clause, nouns):
    tokens = clause.split()
    if not 2 <= len(tokens) <= 12 or any(not re.fullmatch("[a-z]+",x) for x in tokens):
        return None
    if set(tokens) & _STOPS or any(_rgb(x) is not None for x in tokens):
        return None
    hits = [(i, token) for i,token in enumerate(tokens) if token in nouns]
    if len(hits) != 1:
        return None
    i,noun = hits[0]
    tokens[i] = SLOT
    return noun, " ".join(tokens)


def candidate(store, graph_id, program, prompt):
    text = " ".join(prompt.lower().strip().split()).rstrip(".!")
    parts = _JOIN.split(text)
    if len(parts) != 2:
        return None
    for paint, second in (parts, parts[::-1]):
        action = _EDIT.fullmatch(paint)
        if not action:
            continue
        target = re.fullmatch(r"(?:this|the|that) ([a-z]+)", action["target"])
        color = _rgb(action["rgb"])
        if not target or color is None:
            continue
        paint_link = certified_link(store,graph_id,program,target[1])
        if not paint_link:
            continue
        descriptor,actual = _graph(store,graph_id)
        if actual != program:
            continue
        slotted = _surface(second, {p["noun"] for p in descriptor["ports"]})
        if not slotted or slotted[0] == target[1]:
            continue
        noun,shape = slotted
        guard = _owned(descriptor,program,noun)
        if not guard or guard["material_id"] == paint_link["material_id"] or guard["mesh_id"] == paint_link["mesh_id"]:
            continue
        return dict(surface=shape,target=target[1],protected_target=noun,
                    protected_material_id=guard["material_id"],protected_mesh_id=guard["mesh_id"],
                    protected_geometry=guard["geometry"],paint=paint_link,rgb=color)
    return None


def _rule_id(surface):
    return sha256((FAMILY+"\0"+surface).encode()).hexdigest()


def learned(store, binding):
    from moc_router_cycle import active_model
    if not binding:
        return None
    for rule in active_model(store)["rules"]:
        if (rule.get("family") == FAMILY and rule.get("label") == ROLE
                and binding["surface"] in rule.get("surfaces", ())):
            return rule
    return None


def question(prompt, target, protected):
    choices = [f"PAINT {target} KEEP {protected}", f"PAINT {protected} KEEP {target}", "OTHER"]
    return ("Interpret the complete user instruction. PAINT X KEEP Y means the sole change is color "
            "on X, Y stays unchanged, and there is no condition. Choose OTHER for any condition, ambiguity, "
            "extra change or contradiction. Instruction: "+prompt+"\nOptions: "+", ".join(choices)), choices


def _action_question(clause):
    return ("In the following standalone instruction, what is the requested action on the named "
            "object? Answer PRESERVE if it must be left exactly as it is, MODIFY if it should be changed, "
            "or OTHER for ambiguity or conditions. Instruction: "+clause), ["MODIFY","OTHER","PRESERVE"]


def _verify_assets(item, revision, child):
    from scene_revision import read_revision
    for name,expected in (("parent_path",revision),("child_path",child)):
        folder = Path(item[name])
        observed = read_revision(folder,expected["conversation_id"],expected["width"],expected["height"])
        if any(observed.get(k) != val for k,val in expected.items()):
            return False
        if sha256((folder/"scene.mjs").read_bytes()).hexdigest() != expected["module_sha256"]:
            return False
    folder = Path(item["child_path"])
    image = json.loads((folder/"renderer.json").read_bytes())
    call = json.loads((folder/"inference.json").read_bytes())
    confirmation = item["role_check"]
    return (bool(image.get("ok")) and image.get("status") == "rendered" and
            call.get("status") == "generated" and call.get("engine_route")=="hybrid" and
            call.get("teacher_request_id")==item["teacher_id"] and
            call.get("finish_reason")==confirmation.get("teacher_finish")=="eos" and
            confirmation.get("teacher_id") and confirmation["teacher_id"]!=item["teacher_id"] and
            confirmation.get("teacher_provider")==item.get("teacher_provider") and
            call.get("prompt_positions")==item["prompt_positions"]+confirmation["prompt_positions"] and
            call.get("decode_positions")==item["decode_positions"]+confirmation["decode_positions"])


def _public(binding):
    return {k:v for k,v in binding.items() if k != "paint"}


def _tallies(store, item):
    obs = item["parent_scene"]["revision"]
    parent = dict(obs)
    ident = parent.pop("revision_id")
    if _key(parent) != ident or parent["conversation_id"] != item["conversation_id"]:
        return None
    graph_id = parent["graph_id"]
    desc, graph = _graph(store, graph_id)
    if sha256(graph).hexdigest() != parent["source_id"]:
        return None
    initial = _values(desc, parent["overrides"])
    binding = candidate(store,graph_id,graph,item["prompt"])
    if not binding or _public(binding) != item["binding"]:
        return None
    child = dict(item["child_revision"])
    child_id = child.pop("revision_id")
    if (_key(child) != child_id or child["parent"] != ident or child["graph_id"] != graph_id
        or child["request_id"] != item["request_id"] or child["conversation_id"] != parent["conversation_id"]
        or child["source_id"] != parent["source_id"] or child["width"] != parent["width"] or child["height"] != parent["height"]):
        return None
    port=binding["paint"]["material_id"]
    base=next(p["teacher_rgb"] for p in desc["ports"] if p["material_id"]==port)
    if initial.get(port,base)==binding["rgb"] or not _verify_assets(item,parent,child):
        return None
    if (item.get("role_check") or {}).get("teacher_answer","").strip() != "PRESERVE":
        return None
    wanted = {**initial, port:binding["rgb"]}
    from scene_program import emit_scene
    if (_values(desc,child["overrides"]) != wanted or
            sha256(emit_scene(graph,wanted).encode()).hexdigest() != child["module_sha256"]
            or item["teacher_answer"].strip() != question(item["prompt"], binding["target"], binding["protected_target"])[1][0]):
        return None
    # An independently admitted source must have both exclusive endpoints on different
    # materials and a different scene implementation. Bind by name again rather than
    # carrying material or mesh IDs from the observed parent.
    from moc_router_cycle import active_model
    paint = binding["paint"]
    rule = next(r for r in active_model(store)["rules"] if r.get("key") == paint["rule"])
    for other in rule["sources"]:
        d, g = _graph(store, other)
        if other == graph_id or _lineage(_rows(g)) == _lineage(_rows(graph)):
            continue
        changed = _owned(d,g,binding["target"],paint["geometry"])
        preserved = _owned(d,g,binding["protected_target"])
        if (changed and preserved and changed["material_id"] != preserved["material_id"] and
                changed["mesh_id"] != preserved["mesh_id"]):
            return binding, graph_id, other, changed, preserved
    return None


def teach(item, store, nominate):
    def refuse(reason, **details):
        return dict(decision="withheld", rules=[],reason=reason,**details)
    try:
        evidence = _tallies(store,item)
    except (ValueError, OSError, KeyError, StopIteration, TypeError):
        evidence = None
    if not evidence:
        return refuse("The sealed revision, teacher role proposal, authorized paint port or independent scene failed validation.")
    b, graph, other, changed, preserved = evidence
    target, read = b["target"], b["protected_target"]
    def vote(prompt):
        q,options = question(prompt,target,read)
        return nominate(q,options)
    observed, flipped, reject = question(item["prompt"], target, read)[1]
    swapped = b["surface"].replace(SLOT,target)
    question_text = item["prompt"]
    votes = {"observed":vote(question_text),
             "roles_exchanged":vote(f"Repaint the {read} teal. {swapped}.")}
    condition = f"Paint the {target} red only if the {read} is blue."
    q="Is the requested change unconditional, or does it depend on a condition? Instruction: "+condition
    votes["conditional"]=nominate(q,["CONDITIONAL","UNCONDITIONAL"])
    extra=f"Paint the {target} blue and change the {read} to red as well."
    q="Count the different objects explicitly asked to change in this edit. Answer ONE or TWO. Instruction: "+extra
    votes["second_edit"]=nominate(q,["TWO","ONE"])
    votes["modified_object"]=nominate(*_action_question(f"Move the {read} next to the camera."))
    if (votes["observed"] != observed or votes["roles_exchanged"] != flipped or
            votes["conditional"] != "CONDITIONAL" or votes["second_edit"] != "TWO" or votes["modified_object"] != "MODIFY"):
        return refuse("The teacher disagreed on the observed roles, a changed role, or a negative control.",votes=votes)
    approved=[b["surface"]]
    original=b["surface"].replace(SLOT,read)
    q=(f"Paraphrase the quoted instruction using three short, distinct English imperatives. "
       f"Keep the exact noun {read} in each. Preserve the meaning exactly. "
       f"Write one sentence per line, with no numbering or commentary. Instruction: {original}.")
    proposals=nominate(q,None).strip().splitlines()
    for clause in proposals:
        parsed = _surface(clause.strip().lower().rstrip(".!"), {read,target})
        if not parsed or parsed[0]!=read or parsed[1] in approved:
            continue
        surface=parsed[1]
        changed_wording=surface.replace(SLOT,target)
        q=f"Paint the {read} orange. "+changed_wording+"."
        label=vote(q)
        action=nominate(*_action_question(changed_wording))
        votes[surface]={"roles":label,"action":action}
        if label==flipped and action=="PRESERVE":
            approved.append(surface)
    rule = dict(kind="scene",family=FAMILY,key=_rule_id(b["surface"]),label=ROLE,surfaces=approved,
                source_graph=graph,validation_graph=other)
    return dict(decision="verified", rules=[rule], reason="Teacher-nominated preservation on a separately authorized color edit.",
                property="material.color", votes=votes, parent_graph=graph, independent_graph=other,
                observed_surface=b["surface"], source_endpoint=_public(b),
                independent_write=changed, independent_read=preserved,
                foreground_teacher=item["teacher_id"], authorized_paint_rule=b["paint"]["rule"], proposed_surfaces=proposals)


def observe(prompt, mode, binding, on_observation):
    """Ask the connected teacher only when a complete but unlearned edit has two safe endpoints."""
    from moc_router_cycle import _check_ram, _teacher_data, _watched_native
    if mode != "anpm-enabled":
        return None
    check=lambda: _check_ram(10)
    check()
    q, choices = question(prompt,binding["target"],binding["protected_target"])
    vote = _teacher_data(_watched_native(q,choices,check))
    if vote:
        on_observation(vote)
    if (not vote or vote["teacher_finish"] != "eos" or vote["teacher_answer"].strip() != choices[0]):
        raise ValueError("The connected teacher did not verify the requested roles.")
    clause=binding["surface"].replace(SLOT,binding["protected_target"])
    q,options = _action_question(clause)
    confirmation=_teacher_data(_watched_native(q,options,check))
    if confirmation:
        on_observation(confirmation)
    if (not confirmation or confirmation["teacher_finish"]!="eos"
            or confirmation["teacher_answer"].strip()!="PRESERVE"
            or vote["teacher_provider"]!=confirmation["teacher_provider"]):
        raise ValueError("The teacher did not confirm an unconditional instruction to preserve this object.")
    return {**vote,"role_check":confirmation}


def enqueue(store,prompt,receipt,native,parent,binding,parent_path,child_path):
    from moc_router_cycle import _enqueue
    return _enqueue(store, dict(kind="scene", variant="preservation", prompt=prompt,
                    request_id=receipt["request_id"], **native, reason="An unlearned preserved-object clause required the teacher.",
                    parent_scene={"revision":parent}, binding=_public(binding), child_revision=receipt["scene_revision"],
                    parent_path=str(Path(parent_path).resolve()),child_path=str(Path(child_path).resolve()),
                    conversation_id=parent["conversation_id"]), kick=True)
