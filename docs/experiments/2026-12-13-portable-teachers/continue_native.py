"""Carry only the verified Inkling curriculum into the successor store for an authorized teacher."""
from pathlib import Path
import hashlib,json
from moc_portable_teaching import describe,export_store,import_store,get_result,verify_installed
from study import HERE,ORIGINAL,write

def main():
    folder=HERE/"native-lineage"
    folder.mkdir(exist_ok=True)
    bundle=folder/"native-only.bundle"
    dest=folder/"continued-store"
    if bundle.exists() or dest.exists():
        raise ValueError("Preserve the measured native-only transfer")
    before=describe(ORIGINAL)
    assert before['generation']==1 and list(before['lessons'].values())==['line_subtotal']
    exported=export_store(ORIGINAL,bundle)
    imported=import_store(bundle,dest)
    after=describe(dest)
    identifier=next(iter(before['lessons']))
    original_result=get_result(ORIGINAL,identifier)
    new_result=get_result(dest,identifier)
    assert before==after and original_result==new_result and verify_installed(dest,identifier)
    fn=original_result['graph_id']+'.apm'
    blobs=[(s/fn).read_bytes() for s in (ORIGINAL,dest)]
    assert blobs[0]==blobs[1]
    journal=dest/'portable-teaching-v1'/'jobs'
    assert {f.name for f in journal.iterdir()}=={identifier}
    write(folder/"verified.json",dict(source=str(ORIGINAL),destination=str(dest),export_receipt=exported,import_receipt=imported,
         teacher=original_result['teacher_identity'],lesson_id=identifier,source_generation=before['generation'],destination_generation=after['generation'],
         identical_graph=fn,graph_sha256=hashlib.sha256(blobs[0]).hexdigest(),graph_bytes=len(blobs[0]),imported_lesson_ids=sorted(f.name for f in journal.iterdir())))
if __name__=="__main__":main()
