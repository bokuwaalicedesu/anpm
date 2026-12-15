"""Select actual unused definition prompts from SmolTalk's training split."""
from pathlib import Path
import gzip
import json
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from moc_concept_explanation import parse
from moc_admission import ram_admission_store
from moc_explanation_memory import catalog
from inkling import save_report

# An explicit subject list describes this targeted capability control. Every string in it
# is descriptive protocol metadata. It never goes to the router or the teacher.
TERMS = """algorithm,compiler,interpreter,operating system,binary tree,linked list,stack,queue,
cache memory,virtual memory,hash table,recursion,database,spreadsheet,pixel,bitmap,transistor,
electric motor,transformer,capacitor,electric current,resistor,friction,gravity,inertia,
velocity,acceleration,refraction,diffraction,convection,evaporation,condensation,pendulum,
pulley,lever,magnetic field,sound wave,wavelength,solar eclipse,lunar eclipse""".replace("\n","").split(",")


def main():
    corp = Path.home()/".local/share/anpm/corpora/phase3-v1"
    used = {r["id"] for p in (corp/"batches").glob("*.json") for r in json.loads(p.read_bytes()).get("examples",[])}
    subjects=set()
    selected=[]
    store=ram_admission_store(Path.home()/".cache/anpm/study/phase3-first32/before-store")
    present={r["topic"] for r in catalog(store)}
    for p in sorted((corp/"prepared/train").glob("*.jsonl.gz")):
        with gzip.open(p,"rt") as stream:
            if json.loads(next(stream))["source"] != "smol-magpie-ultra":
                continue
        with gzip.open(p,"rt") as stream:
            for n,line in enumerate(stream,1):
                row=json.loads(line)
                if row["id"] in used or len(row["prompt"])>90:
                    continue
                frame=parse(row["prompt"])
                if frame is None or frame.refinement or frame.facet!="what":
                    continue
                subject=frame.subject.casefold()
                import moc_explanation_memory as mem
                if subject not in TERMS or subject in subjects or mem._topic_id(frame.graph_id).hex() in present:
                    continue
                selected.append({"id":"definition-"+str(len(selected)+1),"source_id":row["id"],"lesson":row["prompt"],
                                 "subject":frame.subject,"shard":p.name,"line":n,"source_row":row["row"],
                                 "root_id":frame.root_id,"graph_id":frame.graph_id})
                subjects.add(subject)
                if len(selected)==2:
                    out=HERE/"selection.json"
                    if out.exists() and json.loads(out.read_bytes()) != selected:
                        raise ValueError("Selection differs from frozen record")
                    if not out.exists():
                        save_report(out,selected)
                    print(selected)
                    return
    raise ValueError("Fewer than two eligible new concepts")


if __name__=="__main__":
    main()
