"""Discover links between observed oven readings and admitted, typed temperature graphs.

The training side owns the external-label adapter and a durable visual lesson archive.
No serving prompt, contract pair, evaluation file or example-specific graph is preinstalled here.
"""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from moc_context_links import contract_id, remember, resolve
import moc_grounded as grounded
from moc_grounded_ops import GROUND_OPS, SCHEMA as DAG
import moc_oven_composition as oven
from moc_ram import encode, ensure_dir, fsync_dir
from moc_temperature import oracle

SCHEMA = "anpm.oven-dendrite-observation.v1"
SHORT = {name:key for key,name in oven.TYPE.items()}
TEMP = re.compile(r"(?<![\w.])([-+]?\d+(?:\.\d+)?(?:/\d+)?)\s*°?\s*(Celsius|Fahrenheit|C|F)\b",re.I)


def archived_lesson(folder, case):
    """Reopen the original native result and the exact PNG referenced by this lesson."""
    return {"schema":SCHEMA,"image":folder/"assets"/(case["id"]+".png"),"truth":case["truth"],
            "prompt":case["prompt"],"teacher":json.loads((folder/"teacher"/(case["id"]+".json")).read_text())}


def packed_write(path, data):
    """Content addresses make concurrent publication and retries idempotent."""
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("Conflicting grounded lesson content")
        return
    ensure_dir(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        tmp=Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        try:
            os.link(tmp,path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError("Concurrent grounded lesson content differs")
        fsync_dir(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def receive(directory, lesson):
    png=Path(lesson["image"])
    if png.stat().st_size > 16_000_000:
        raise ValueError("Grounded lesson exceeds PNG limit")
    data=png.read_bytes()
    digest=sha256(data).hexdigest()
    raw, prompt, truth = lesson["teacher"], lesson["prompt"], lesson["truth"]
    tag=raw["native"]
    if (raw.get("mode")!="control" or raw["route"]!="inkling" or tag["route"]!="inkling" or raw["id"]!=tag["request_id"]
            or raw["prompt_rows"]<=0 or raw["finish_reason"]!="eos" or raw["prompt"]!=prompt):
        raise ValueError("Requires completed native Inkling evidence for this prompt")
    target=oven.bind(prompt)
    source=truth["source_unit"]
    if source not in oven.TYPE or target!=truth["target_unit"] or oven.OTHER[source]!=target:
        raise ValueError("Ground-truth unit or requested result does not match the prompt")
    x,y=Fraction(truth["source_value"]),Fraction(truth["target_value"])
    if oracle(source,x)!=y:
        raise ValueError("Ground truth disagrees with independent calibration points")
    answer=raw["answer"].replace("**","")
    if re.search(r"\b(?:not|if|maybe|unknown|unclear|cannot)\b",answer,re.I):
        raise ValueError("Conditional or uncertain visible observation")
    readings=[(unit[0].upper(),Fraction(n)) for n,unit in TEMP.findall(answer)]
    if (target,y) not in readings or any((u,n) not in ((target,y),(source,x)) for u,n in readings):
        raise ValueError("Visible teacher answer disagrees with the unit-labelled observation")
    marker=prompt+"\nRequest observations:\n"
    before,sep,rest=raw["rendered_prompt"].rpartition(marker)
    if not sep or not before.endswith("<|content_text|>"):
        raise ValueError("Teacher request evidence is missing")
    evidence,end=json.JSONDecoder().raw_decode(rest)
    if (rest[end:]!="<|end_message|>" or evidence.get("image_sha256")!=digest
            or evidence.get("attachment")!=png.name or not isinstance(evidence.get("OCR from the attached PNG"),list)):
        raise ValueError("Teacher saw different image evidence")
    receipt={"schema":SCHEMA,"prompt":prompt,"image_sha256":digest,"truth":truth,
             "teacher_request_id":raw["id"],"teacher_answer":answer,"ocr":evidence["OCR from the attached PNG"]}
    encoded=encode(receipt)
    packed_write(directory/"images"/(digest+".png"),data)
    packed_write(directory/"receipts"/(sha256(encoded).hexdigest()+".json"),encoded)


def contract_ports(rows):
    producers, consumers = [], []
    for row in rows:
        graph,context=row.get("graph"),row["contract"]
        if not graph or graph.get("schema")!=DAG:
            continue
        try:
            grounded.validate(graph,context["format"])
            last=graph["nodes"][graph["output"]]
            inputs,output=GROUND_OPS[last["op"]]
            if output=="Oven report":
                ocr=oven.unique_op(graph,"read_ocr")
                reading=oven.unique_op(graph,"oven_readout")
                if graph["nodes"][reading]["inputs"]==[ocr]:
                    producers.append((row,ocr))
            elif len(inputs)==2 and all(t in SHORT for t in inputs) and inputs[0]!=inputs[1]:
                # The grounded renderer consumes the source reading and the computed
                # absolute value. Discover the direction from declared operand types.
                start=graph["nodes"][last["inputs"][0]]
                if GROUND_OPS[start["op"]]==((),inputs[0]):
                    consumers.append((row,SHORT[inputs[0]],SHORT[inputs[1]]))
        except (ValueError,KeyError,IndexError,TypeError):
            continue
    return producers,consumers


def observe(row, ocr, path, rec):
    if path.stat().st_size>16_000_000:
        raise ValueError("Stored lesson exceeds PNG limit")
    pix=path.read_bytes()
    if sha256(pix).hexdigest()!=rec["image_sha256"]:
        raise ValueError("Stored PNG differs from teacher-bound pixels")
    _,values=grounded.evaluate(row["graph"],{"domain":"oven"},{"image":path},output_node=ocr)
    lines=values[ocr]
    seen=[{"text":l.text,"bounds":[l.left,l.top,l.right,l.bottom]} for l in lines]
    if seen!=rec["ocr"]:
        raise ValueError("OCR export differs from the teacher observations")
    displays=oven.displayed(lines)
    t=rec["truth"]
    if t["source_unit"] not in displays or Fraction(displays[t["source_unit"]])!=Fraction(t["source_value"]):
        raise ValueError("Producer export disagrees with source truth")
    if t["target_unit"] in displays and Fraction(displays[t["target_unit"]])!=Fraction(t["target_value"]):
        raise ValueError("Displayed second scale contradicts ground truth")
    return displays[t["source_unit"]]


def discover(store, lesson=None, changed_contract=None, *, check=None):
    if lesson is None and changed_contract is None and check is None:
        import ctypes as C
        import os
        from moc_native_grounded import lib as _glib, raise_grounded, take_json as _gtake

        root = Path(getattr(store, "path", store)).expanduser().resolve()
        out = C.c_void_p()
        rc = _glib().anpm_grounded_dendrites_discover(os.fsencode(root), C.byref(out))
        if rc < 0:
            raise_grounded(ValueError)
        return _gtake(out) if out.value else {k: [] for k in ("candidates", "registered", "existing", "rejected")}
    result={k:[] for k in ("candidates","registered","existing","rejected")}
    directory=Path(store.path)/"grounded-lessons"
    if lesson and lesson.get("schema")!=SCHEMA and changed_contract is None:
        return result
    if lesson and lesson.get("schema")==SCHEMA:
        try:
            receive(directory,lesson)
        except grounded.EXPECTED_ERRORS as exc:
            result["rejected"].append({"reason":str(exc)})
            return result
    files=sorted((directory/"receipts").glob("*.json"))
    if not files:
        return result
    producers,consumers=contract_ports(store.iter_records(include_evidence=False))
    if changed_contract is not None and not any(row[0]["contract"]==changed_contract for row in producers+consumers):
        return result
    support=defaultdict(list)
    refs={}
    # A typed candidate must survive every applicable receipt, including the
    # agreement check between the teacher's image evidence and the actual OCR export.
    failures=set()
    for file in files:
        if check is not None:
            check()
        try:
            data=file.read_bytes()
            if sha256(data).hexdigest()!=file.stem:
                raise ValueError("Grounded receipt digest mismatch")
            rec=json.loads(data)
            if rec["schema"]!=SCHEMA:
                raise ValueError("Unrecognized grounded receipt")
            t=rec["truth"]
            if not re.fullmatch(r"[0-9a-f]{64}",rec["image_sha256"]):
                raise ValueError("Invalid archived PNG identity")
            path=directory/"images"/(rec["image_sha256"]+".png")
            for producer,ocr in producers:
                observed = None
                for consumer,src,dst in consumers:
                    if src!=t["source_unit"] or dst!=t["target_unit"]:
                        continue
                    a,b=producer["contract"],consumer["contract"]
                    role=f"convert_oven_{src}_to_{dst}"
                    group=(contract_id(a),role)
                    key=(group,contract_id(b))
                    refs[key]=(a,role,b,oven.TYPE[src],oven.TYPE[dst])
                    try:
                        if observed is None:
                            observed=observe(producer,ocr,path,rec)
                        current=observed
                        g=consumer["graph"]
                        oven.ports(producer["graph"],g,src)
                        _,values=grounded.evaluate(g,{"domain":"temperature","source_unit":src,"number":current},{})
                        exported=g["nodes"][g["output"]]["inputs"][1]
                        if values[exported]!=Fraction(t["target_value"]):
                            raise ValueError("Candidate numerical output disagrees with observation")
                        support[key].append({"receipt":file.stem,"teacher_id":rec["teacher_request_id"],
                                             "png":rec["image_sha256"],"source":str(Fraction(current))})
                    except grounded.EXPECTED_ERRORS as exc:
                        failures.add(key)
                        result["rejected"].append({"parent":key[0][0],"target":key[1],"receipt":file.stem,"reason":str(exc)})
        except grounded.EXPECTED_ERRORS as exc:
            result["rejected"].append({"reason":str(exc),"receipt":file.name})
            # A corrupt receipt could remove contrary evidence. Do not admit from a partial archive.
            return result
    qualified=defaultdict(list)
    for key,ref in refs.items():
        evidence=support[key]
        candidate={"parent":key[0][0],"target":key[1],"role":ref[1],"input_type":ref[3],"output_type":ref[4],
                   "observations":evidence}
        result["candidates"].append(candidate)
        if key in failures or any(len({r[field] for r in evidence})<2 for field in ("teacher_id","png","source")):
            result["rejected"].append({**candidate,"reason":"Requires two agreeing independent changed readings"})
        else:
            qualified[key[0]].append((candidate,ref))
    for choices in qualified.values():
        if len(choices)!=1:
            result["rejected"].extend({**c,"reason":"Multiple indistinguishable target graphs"} for c,_ in choices)
            continue
        candidate,ref=choices[0]
        if resolve(store.path,*ref):
            result["existing"].append({**candidate,"reason":"Recovered a previously qualified typed link"})
        else:
            remember(store.path,*ref)
            result["registered"].append({**candidate,"reason":"Unique typed candidate agrees with separate Inkling observations"})
    return result
