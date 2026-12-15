"""Recover each ordinary stream source and its original changed-input challenge."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
REFERENCES = {
    131: ("129-136", 49, 54),
    138: ("138-144", 35, 23),
    145: ("145-152", 1, 3),
}


def write(path, payload):
    with path.open("x") as fp:
        json.dump(payload,fp,indent=2,ensure_ascii=False)
        fp.write("\n")


def main(group, ids):
    source, rows=[],[]
    for n in ids:
        sub, raw, changed = REFERENCES[n]
        batch = HERE.parent / sub
        for stem, expected, prefix in [("repeat-",raw,"S"),("",changed,"F")]:
            r=json.loads((batch/(stem+"after.json")).read_bytes())
            assert not r["socket_attempts"]
            item=next(a for a in r["rows"] if a["case"]["ordinal"]==n)
            case=dict(ordinal=n,id=f"{prefix}{n}",prompt=item["case"]["prompt"],eligible=True,answer=expected)
            rows.append(dict(**{k:v for k,v in item.items() if k!="case"},case=case,
                             original_file=f"{sub}/{stem}after.json",original_network_namespace=r["network_namespace"]))
            source.append(case)
    path=HERE/(group+"-targets.json")
    write(path,source)
    digest=sha256(path.read_bytes()).hexdigest()
    write(path.with_name(group+"-targets.freeze.json"),dict(panel_sha256=digest,utc=datetime.now(timezone.utc).isoformat()))
    write(path.with_name(group+"-targets.before.json"),dict(panel_sha256=digest,socket_attempts=[],
           network_namespace="See per-row source namespaces",origin="Archived first-batch post-training traces",rows=rows))


if __name__=="__main__":
    main("integers",[131,145])
    main("interval",[138])
