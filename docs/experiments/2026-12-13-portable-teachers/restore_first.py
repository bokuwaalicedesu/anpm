"""Recover the first reviewed generation and prove every archived file digest before using it."""
from pathlib import Path
import hashlib,json,shutil
from grade import HERE
from inkling import save_report
from study import write,files,score

def main():
    source=HERE/"reverse/growing-store"; target=HERE/"reverse/first-generation"
    trial=json.loads((HERE/"reverse/inkling.json").read_bytes())
    expected=trial["storage_after"]["files"]
    for name,metadata in expected.items():
        out=target/name;out.parent.mkdir(parents=True,exist_ok=True)
        if name=="portable-teaching-v1/catalog.json":
            cat=trial["catalog_after"]
            save_report(out,dict(version=1,generation=cat["generation"],lessons=cat["lessons"]))
        else: shutil.copy2(source/name,out)
    assert files(target)["files"]==expected
    write(HERE/"reverse/first-generation-verified.json",dict(file_count=len(expected),identical_files=expected))
    current=HERE/"reverse/only-Inkling.json"; current.rename(HERE/"legacy-path-diagnostic/single-pathway-recheck.json")
    score("only-Inkling",target,current)
if __name__=="__main__":main()
